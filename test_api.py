
import pytest
from fastapi.testclient import TestClient

import database
import api


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Use a temporary database for testing
    test_db = tmp_path / "test_orders.db"

    monkeypatch.setattr(database, "DB_PATH", test_db)# temporarily swaps databse.DB_PATH TO  test__orders.db
    monkeypatch.setenv("API_SECRET_KEY", "test-secret")# 

    database.init_db()

    return TestClient(api.app)# can used to simulatee fastapi in python memory directly no internet needed 

 


def test_get_orders_without_api_key_returns_401(client):
    response = client.get("/orders")
    assert response.status_code == 401


def test_get_orders_with_valid_api_key(client):
    headers = {"X-API-Key": "test-secret"}

    response = client.get("/orders", headers=headers)

    assert response.status_code == 200
    assert response.json() == []#  when there are zero records instead of crashing 

def test_delete_pending_order_restores_stock(client):
    headers={"X-API-Key":"test-secret"}
    create_res = client.post("/orders",json={"customer":"Suman","product":"Black Hoodie","quantity":2},headers=headers)
    assert create_res.status_code == 201
    order_id = create_res.json()["order"]["order_id"]
    assert create_res.json()["order"]["remaining_stock"] == 8 


    del_res=client.delete(f"/orders/{order_id}",headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["stock_restored"] is True
    products = database.get_all_products()
    product = next((p for p in products if p["name"] =="Black Hoodie"))
    assert product["stock"] == 10 

def test_payment_idempotency_and_cannot_delete_paid_order(client):
    headers={"X-API-Key":"test-secret"}
    create_res = client.post("/orders",json={"customer":"Suman","product":"Black Hoodie","quantity":2},headers=headers)
    assert create_res.status_code == 201 
    order_id = create_res.json()["order"]["order_id"]
    pay1  =client.post(f"/orders/{order_id}/pay", json={"provider":"eSewa","transaction_id":"ESW-TEST-1","amount":5000.0},headers=headers)
    assert pay1.status_code == 200 
    assert pay1.json()["status"] == "paid"
    pay2 = client.post(f"/orders/{order_id}/pay",json={"provider":"Khalti","transaction_id":"KHL-TEST-2", "amount":5000.0},headers=headers)
    assert pay2.status_code==400

    del_res=client.delete(f"/orders/{order_id}",headers=headers)
    assert del_res.status_code == 400 

def test_ai_quote_then_confirm_deducts_stock(client, monkeypatch):
    def fake_ai(message):
        return {
            "intent": "ORDER",
            "is_order": True,
            "customer": "Suman",
            "product": "Casual Cap",
            "quantity": 2,
        }

    monkeypatch.setattr(api, "extract_order_from_txt", fake_ai)

    # 1. Create Quote
    quote = client.post("/orders/ai", json={"message": "2 casual caps please"})
    assert quote.status_code == 201
    assert quote.json()["status"] == "quoted"
    order_id = quote.json()["order"]["order_id"]

    # 2. Check stock before confirm (should still be 15)
    products = database.get_all_products()
    cap = next(p for p in products if p["name"] == "Casual Cap")
    assert cap["stock"] == 15

    # 3. Confirm order with valid delivery payload
    confirm_payload = {
        "customer_name": "Suman",
        "phone": "9812345678",
        "address": "Kathmandu",
        "payment_method": "COD",
    }
    confrim_res = client.post(f"/orders/{order_id}/confirm", json=confirm_payload)
    assert confrim_res.status_code == 200
    assert confrim_res.json()["status"] == "order_confirmed"

    # 4. Check stock after confirm (should be deducted to 13)
    products = database.get_all_products()
    cap = next(p for p in products if p["name"] == "Casual Cap")
    assert cap["stock"] == 13

    # 5. Try confirming again (must fail with 400!)
    confirm_again = client.post(f"/orders/{order_id}/confirm", json=confirm_payload)
    assert confirm_again.status_code == 400
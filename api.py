import os 
import hmac 
from typing import Literal
from dotenv import load_dotenv
from fastapi import FastAPI ,HTTPException,status,Response,Depends,Security
from fastapi.security import APIKeyHeader
from pathlib import Path
from fastapi.responses import FileResponse 
from pydantic import BaseModel ,Field
from ai_extractor import extract_order_from_txt 

from database import(

    init_db,
    create_order_with_inventory,
    get_all_products,
    get_all_orders,
    get_order_by_id,
    delete_order, 
    calculate_metrics_from_db,
    create_quote,
    confirmed_order,
    process_payment,
    get_order_receipt_data
    


)

app =FastAPI()


init_db()
load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")
api_key_header =  APIKeyHeader(name="X-API-Key", auto_error=False)
def verify_api_key(api_key: str | None = Security(api_key_header)):
    expected_key = os.getenv("API_SECRET_KEY")
    if not expected_key:
        raise HTTPException(status_code=500, detail=" Server API  key is  not configured")
    if not api_key or not  hmac.compare_digest(api_key, expected_key):
        raise HTTPException(status_code=401, detail="Invalid API key")

class OrderCreate(BaseModel):
    customer:str = Field(...,min_length=1,max_length=100)
    product:str = Field(...,min_length=1,max_length=100)
    quantity :int = Field(...,gt=0,le=100)
    


class NaturalOrderRequest(BaseModel):
    message:str  = Field(..., min_length=1, max_length=500)
class PaymentRequest(BaseModel):
    provider:Literal["eSewa","Khalti"]
    transaction_id:str=Field(... ,min_length=3)
    amount: float = Field(..., gt=0)
@app.get("/")
def health_check():
    return {"status": "ok", "message": "AI Customer Order API is running", "docs": "/docs"}


@app.post("/orders/ai", status_code=status.HTTP_201_CREATED)
def create_ai_order(payload: NaturalOrderRequest, response: Response):

    extracted = extract_order_from_txt(payload.message)

    intent = extracted.get("intent", "INQUIRY")
    if intent == "ERROR":
        raise HTTPException(status_code=503,detail="AI service temporarily unavailable. Please try again later.")

    if not extracted.get("is_order") or intent != "ORDER" or not extracted.get("product"):
        
        response.status_code = status.HTTP_200_OK
        products = get_all_products()
        in_stock = [f"{p['name']} (Rs. {p['price']})" for p in products if p["stock"] > 0]
        return {
            "status": "clarification_needed",
            "intent": intent,
            "reply": f"Hi! Here is what we currently have in stock: {', '.join(in_stock)}. Which item and quantity would you like to order?",
        }
    if extracted["quantity"] <= 0 or extracted["quantity"] > 100:
        raise HTTPException(status_code=400, detail="Quantity must be between 1 and 100.")
    result = create_quote(
        extracted["customer"],
        extracted["product"],
        extracted["quantity"],
    )
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["error"])

    return {
        "status": "quoted",
        "message": "Order quote created! Confirmation required.",
        "reply": f"Hi {result['customer']}! Quote #{result['order_id']} for {result['quantity']}x {result['product']} is Rs. {result['total_price']}. Please confirm order #{result['order_id']} to reserve stock.",
        "order": result,
    }
@app.get("/orders", dependencies=[Depends(verify_api_key)])
def get_orders():
    return get_all_orders()


@app.get("/metrics",dependencies=[Depends(verify_api_key)])
def get_metrics():
    return calculate_metrics_from_db()

@app.get("/orders/{order_id}",dependencies=[Depends(verify_api_key)])

def get_order(order_id: int):
    found= get_order_by_id(order_id)
    if found is None :
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,detail="Order not found ")
    return found 

@app.get("/orders/{order_id}/receipt", dependencies=[Depends(verify_api_key)])

def download_receipt(order_id :int):
    data=get_order_receipt_data(order_id)
    if data is None: 
        raise HTTPException (status_code=404,detail="Order not found ")
    if data["status"] == "QUOTED":
        raise HTTPException (status_code=400 , detail="Order is only QUOTED. Confirm it first to get a recipt.")
    total=data["quantity"]*data["price"]
    if data["provider"] is not None:
        payment_info = (
            f"Payment Method : {data['provider']}\n"
            f"Transaction ID : {data['transaction_id']}\n"
            f"Paid At        : {data['paid_at']}"
    )
    else:
        payment_info = "Payment Status : Unpaid (Payment Pending)"

    receipt_text = f"""========================================
          ORDER RECEIPT
========================================
Order ID       : #{data['order_id']}
Customer       : {data['customer']}
Product        : {data['product']}
Quantity       : {data['quantity']}
Unit Price     : Rs. {data['price']}
Total Amount   : Rs. {total}
Order Status   : {data['status']}
----------------------------------------
{payment_info}
========================================
Thank you for shopping with us!
"""

    receipt_dir = Path(__file__).resolve().parent / "receipts"
    receipt_dir.mkdir(exist_ok=True)
    file_path = receipt_dir / f"receipt_{order_id}.txt"
    file_path.write_text(receipt_text, encoding="utf-8")

    return FileResponse(
        path=file_path,
        media_type="text/plain",
        filename=f"receipt_order_{order_id}.txt",
    )

    
@app.post("/orders/{order_id}/pay", dependencies=[Depends(verify_api_key)])
def payments(order_id:int, payment:PaymentRequest):
    result=process_payment(order_id,payment.provider,payment.transaction_id,payment.amount)
    
    if not result["success"]:
    
        if "missing" in result["error"].lower():
            raise HTTPException(status_code=404,detail=result["error"])
            
        raise HTTPException(status_code=400,detail=result["error"])
        
    return {"status": "paid", "reply": f"Payment of Rs. {result['amount_paid']} received via {result['provider']}! Order #{result['order_id']} is now PAID.", "payment": result}
@app.post("/orders",status_code=status.HTTP_201_CREATED,dependencies=[Depends(verify_api_key)])
def create_order(new_order: OrderCreate):
    if new_order.quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity and price must be greater than 0 ")
 
    result= create_order_with_inventory(
            new_order.customer,
            new_order.product,
            new_order.quantity,
    )
    
    
    if result["success"]==False:
        raise HTTPException(status_code=400,detail=result["error"])
    
    
    return {"message": "Order created successfully in SQL database!" , "order":result}


@app.delete("/orders/{order_id}",dependencies=[Depends(verify_api_key)])
def cancel_order(order_id :int ):
    result = delete_order(order_id)
    if not result["success"]:
        if "missing" in result["error"].lower():
            raise HTTPException(status_code=404,detail=result["error"])
        raise HTTPException(status_code=400, detail=result["error"])
        
    return{"message": f"order{order_id} deleted successfully",
           "stock_restored":result["stock_restored"],}
   
@app.post("/orders/{order_id}/confirm")
def confirm_customer_order(order_id:int):
    result=confirmed_order(order_id)
    if not result["success"]:

        if "missing" in result["error"].lower():
             raise HTTPException(status_code=404,detail=result["error"])
        
        raise HTTPException(status_code=400,detail=result["error"])
    
    return{
        "status": "order_confirmed",
        "reply": f"Order #{result['order_id']} for {result['quantity']}x {result['product']} is confirmed! Total: Rs. {result['total_price']}.",
        "order": result,
    }

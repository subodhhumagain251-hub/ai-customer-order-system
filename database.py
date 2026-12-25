import sqlite3
from pathlib import Path
DB_PATH = Path(__file__).resolve().parent / "orders.db"
from datetime import datetime


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute(""" 
        CREATE TABLE IF NOT EXISTS orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer TEXT NOT NULL,
            product TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            phone TEXT,
            address TEXT,
            payment_method TEXT DEFAULT 'COD',
            status TEXT DEFAULT 'PENDING'
        )
    """)
   


    #2 products table 
    cursor.execute(""" CREATE TABLE IF NOT EXISTS products(
    product_id INTEGER PRIMARY KEY AUTOINCREMENT ,
    name TEXT NOT NULL UNIQUE,
    price REAL NOT NULL,
    stock INTEGER NOT NULL )""")

    cursor.execute("SELECT COUNT (*) FROM products")
    if cursor.fetchone()[0] == 0:
        cursor.executemany(""" INSERT INTO products (name,price,stock)
                            VALUES(?,?,?)"""
                           ,[("Black Hoodie",2500.0,10),
                             ("White T-Shirt",800.0,25),
                             ("Casual Cap",500.0,15)
                             ])
    cursor.execute("""CREATE TABLE IF NOT EXISTS payments (
        payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        provider TEXT NOT NULL,
        transaction_id TEXT NOT NULL UNIQUE,
        amount REAL NOT NULL,
        paid_at TEXT NOT NULL
    )""")
    
    conn.commit()
    conn.close()
    print("Database and 'orders' table initialized successfully")
  
def get_all_products():
    conn =sqlite3.connect(DB_PATH)
    conn.row_factory=sqlite3.Row
    cursor= conn.cursor()
    cursor.execute("SELECT * FROM products")
    rows=cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows ]


def add_order_to_db(customer, product, quantity, price):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(""" 
        INSERT INTO orders (customer, product, quantity, price)
        VALUES (?, ?, ?, ?)
    """, (customer, product, quantity, price))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id

def create_order_with_inventory(customer, product_name, quantity):
    if quantity <= 0:
        return {"success": False, "error": "Quantity must be greater than 0"}

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.cursor()

        cursor.execute(
        "SELECT * FROM products WHERE name = ? COLLATE NOCASE",
        (product_name,)
    )
        product = cursor.fetchone()

        if product is None:
            
            return {"success": False, "error": "Product not found in store catalog"}

    # Atomic stock check + deduction (replaces your old new_stock & UPDATE lines)
        cursor.execute(
            "UPDATE products SET stock = stock - ? WHERE product_id = ? AND stock >= ?",
            (quantity, product["product_id"], quantity),
    )
        if cursor.rowcount == 0:
           
            return {"success": False, "error": f"Insufficient stock! Only {product['stock']} available."}

        new_stock = product["stock"] - quantity
        official_price = product["price"]

        cursor.execute(
        """
        INSERT INTO orders (customer, product, quantity, price, status)
        VALUES (?, ?, ?, ?, "PENDING")
        """,
        (customer, product["name"], quantity, official_price),
    )
        order_id = cursor.lastrowid
        conn.commit()
    
        return {
        "success": True,
        "order_id": order_id,
        "customer": customer,
        "product": product["name"],
        "quantity": quantity,
        "unit_price": official_price,
        "total_price": (quantity * official_price),
        "remaining_stock": new_stock,
    }
    except Exception as e:
        conn.rollback()
        return{"success":False,"error":f"Database error: {str(e)}"}
    finally:
        conn.close()

def get_all_orders():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders")
    rows = cursor.fetchall()
    conn.close()

    orders_list = []
    for row in rows:
        orders_list.append(dict(row))

    return orders_list


def get_order_by_id(order_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)) 
    row = cursor.fetchone()
    conn.close()

    if row is None:
        return None
    return dict(row)


def delete_order(order_id):
    conn = sqlite3.connect(DB_PATH) 
    conn.row_factory=sqlite3.Row
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        
        order =cursor.fetchone()
        if order is None :
            return {"success":False ,"error":"order is missing"}
        if order["status"] not in  ("QUOTED","PENDING"):
                return {f"success":False,"error":"Cannot delete order that is {order['status']}"}
        if order["status"]=="PENDING":
            cursor.execute("UPDATE products SET stock = stock + ? WHERE name = ? COLLATE NOCASE", (order["quantity"], order["product"]  ))
        cursor.execute("DELETE FROM orders WHERE order_id =?",(order_id,))
        conn.commit()
        return{"success":True ,"stock_restored":order["status"]=='PENDING'}
    
        
        
    

    except Exception as e:
        conn.rollback()
    
        return {"success": False, "error": f"Database error:{str(e)}"}
    finally:
            conn.close()

def calculate_metrics_from_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""  
        SELECT 
            COALESCE(SUM(quantity), 0) AS total_items_sold,
            COALESCE(SUM(quantity * price), 0) AS total_revenue
        FROM orders
        WHERE status !='QUOTED'
    """)
    row = cursor.fetchone()
    conn.close()

    return {
        "total_items_sold": row[0],
        "total_revenue": row[1]
    }

def create_quote(customer,product_name,quantity):
    if quantity <=0:
        return {"success":False,"error":"Quantity must be greater than zero"}
    conn =sqlite3.connect(DB_PATH)

    conn.row_factory=sqlite3.Row
    cursor=conn.cursor()
    cursor.execute("SELECT * FROM products WHERE name = ? COLLATE NOCASE",(product_name,))
    product =cursor.fetchone()
    
    if product is None :
        conn.close()
        return {"success":False,"error":"Products is missing "}
    if product["stock"] < quantity:
        conn.close()
        return {"success": False, "error": f"Insufficient stock! Only {product['stock']} available."}
   
    cursor.execute(
            """
            INSERT INTO orders (customer, product, quantity, price, status)
            VALUES (?, ?, ?, ?, "QUOTED")
            """,
            (customer, product["name"], quantity,product["price"] ),
        )

    order_id=cursor.lastrowid
    conn.commit()
    conn.close()
    return{"success":True,
           "order_id":order_id,
           "customer":customer,
           "product":product["name"],
           "quantity":quantity,
           "unit_price":product["price"],
           "total_price":quantity*product["price"],
           "status":"QUOTED"}
    
def confirmed_order(order_id, customer_name=None, phone=None, address=None, payment_method="COD"):
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        order = cursor.fetchone()

        if order is None:
            return {"success": False, "error": "Order is missing"}
        if order["status"] != "QUOTED":
            return {"success": False, "error": f"Order is already {order['status']}, cannot confirm again."}

        cursor.execute(
            "UPDATE products SET stock = stock - ? WHERE name = ? COLLATE NOCASE AND stock >= ?",
            (order["quantity"], order["product"], order["quantity"]),
        )
        if cursor.rowcount == 0:
            return {"success": False, "error": "Insufficient stock to confirm order"}

        final_customer = customer_name if customer_name else order["customer"]

        cursor.execute(
            """
            UPDATE orders 
            SET status = 'PENDING', customer = ?, phone = ?, address = ?, payment_method = ?
            WHERE order_id = ?
            """,
            (final_customer, phone, address, payment_method, order_id),
        )
        conn.commit()
        return {
            "success": True,
            "order_id": order_id,
            "customer": final_customer,
            "product": order["product"],
            "quantity": order["quantity"],
            "total_price": order["quantity"] * order["price"],
            "phone": phone,
            "address": address,
            "payment_method": payment_method,
            "status": "PENDING",
        }
    except Exception as e:
        conn.rollback()
        return {"success": False, "error": f"Database error: {str(e)}"}
    finally:
        conn.close()
def process_payment(order_id,provider,transaction_id,amount):
    conn=sqlite3.connect(DB_PATH,timeout=15.0)
    conn.row_factory=sqlite3.Row
    cursor=conn.cursor()
    
    cursor.execute("SELECT * FROM orders where order_id =?",(order_id,))
    order=cursor.fetchone()
    if order is None:
        conn.close()
        return {"success":False,"error":"Order is missing"}
    if order["status"] == "PAID":
        conn.close()
        return{"success":False,"error":"Order is already PAID"}
    if order["status"] !="PENDING":
        conn.close()
        return{"success":False,"error":f"Order must be PENDING before payment(current:{order['status']})"}
    expected_total=order["quantity"]* order["price"]
    if amount  != expected_total:
        conn.close()
        return{"success":False,"error":f"Invalid amount! Expected Rs.{expected_total}"}
    try:
        cursor.execute("UPDATE orders SET status='PAID' WHERE order_id = ? AND status = 'PENDING'", (order_id,))
        paid_at=datetime.now().isoformat()
        if cursor.rowcount==0:
            conn.rollback()
            
            conn.close()
            return {"success": False, "error": "Order was already paid or is not PENDING."}
        cursor.execute(""" 
        INSERT INTO payments(order_id,provider,transaction_id,amount,paid_at)
        VALUES(?,?,?,?,?)""",(order_id,provider,transaction_id,amount,paid_at))
        conn.commit()
        conn.close()
        return{
            "success":True,
            "order_id":order_id,
            "provider":provider,
            "transaction_id":transaction_id,
            "amount_paid":amount,
            "paid_at":paid_at,
            "status":'PAID',


        }
    except sqlite3.IntegrityError:
        conn.rollback()
        conn.close()
        return{"success":False,"error":"Duplicate transaction ID!"}
def get_order_receipt_data(order_id):
    
    conn=sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor=conn.cursor()

    cursor.execute("""SELECT o.order_id,o.customer,o.product,o.quantity,o.price,o.status,
    p.provider,p.transaction_id,p.paid_at FROM orders o 
    LEFT JOIN payments p ON o.order_id=p.order_id WHERE o.order_id=?""",(order_id,))
    row= cursor.fetchone()
    conn.close()
    if row is None:
        return None 
    return dict(row)

def ship_order(order_id):
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        order = cursor.fetchone()

        if order is None:
            return {"success": False, "error": "Order not found"}
        if order["status"] not in ("PENDING", "PAID"):
            return {"success": False, "error": f"Cannot ship order with status '{order['status']}'"}

        cursor.execute("UPDATE orders SET status = 'SHIPPED' WHERE order_id = ?", (order_id,))
        conn.commit()
        return {"success": True, "order_id": order_id, "status": "SHIPPED"}
    except Exception as e:
        conn.rollback()
        return {"success": False, "error": f"Database error: {str(e)}"}
    finally:
        conn.close()


def deliver_order(order_id):
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        order = cursor.fetchone()

        if order is None:
            return {"success": False, "error": "Order not found"}
        if order["status"] != "SHIPPED":
            return {"success": False, "error": f"Order must be 'SHIPPED' before delivery (current: '{order['status']}')"}

        cursor.execute("UPDATE orders SET status = 'DELIVERED' WHERE order_id = ?", (order_id,))

        # Automatic Cash on Delivery (COD) payment recording!
        payment_recorded = False
        if order["payment_method"] == "COD":
            paid_at = datetime.now().isoformat()
            txn_id = f"COD-{order_id}-{int(datetime.now().timestamp())}"
            total = order["quantity"] * order["price"]
            cursor.execute(
                """
                INSERT INTO payments (order_id, provider, transaction_id, amount, paid_at)
                VALUES (?, 'COD_CASH', ?, ?, ?)
                """,
                (order_id, txn_id, total, paid_at),
            )
            payment_recorded = True

        conn.commit()
        return {
            "success": True,
            "order_id": order_id,
            "status": "DELIVERED",
            "payment_collected": payment_recorded,
        }
    except Exception as e:
        conn.rollback()
        return {"success": False, "error": f"Database error: {str(e)}"}
    finally:
        conn.close()
if __name__ == "__main__":
    init_db()


    

    

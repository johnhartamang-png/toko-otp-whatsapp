import hashlib
import os
import random
import sqlite3
from flask import Flask, jsonify, render_template, request, session

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-otp-wa-2026")
DB_NAME = "database.db"

HARGA_NOMOR = {
    "Indonesia": 15000,
    "Malaysia": 20000,
    "USA": 25000,
}


def hash_password(password):
  return hashlib.sha256(password.encode("utf-8")).hexdigest()


def get_db():
  conn = sqlite3.connect(DB_NAME)
  conn.row_factory = sqlite3.Row
  return conn


def init_db():
  conn = get_db()
  cursor = conn.cursor()

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            balance INTEGER NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS stock_numbers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            service TEXT NOT NULL DEFAULT 'WhatsApp',
            server_name TEXT NOT NULL DEFAULT 'Server Reguler',
            country TEXT NOT NULL,
            phone_number TEXT UNIQUE NOT NULL,
            price INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'AVAILABLE',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL DEFAULT 1,
            service TEXT NOT NULL DEFAULT 'WhatsApp',
            server_name TEXT NOT NULL DEFAULT 'Server Reguler',
            country TEXT NOT NULL,
            phone_number TEXT NOT NULL,
            price INTEGER NOT NULL,
            payment_method TEXT NOT NULL DEFAULT 'SALDO',
            payer_note TEXT,
            otp_code TEXT,
            status TEXT DEFAULT 'MENUNGGU_OTP',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS topups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL DEFAULT 1,
            amount INTEGER NOT NULL,
            unique_amount INTEGER NOT NULL,
            bonus_amount INTEGER NOT NULL DEFAULT 0,
            method TEXT NOT NULL DEFAULT 'QRIS',
            status TEXT NOT NULL DEFAULT 'PENDING',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)

  cursor.execute(
      "INSERT OR IGNORE INTO users (id, full_name, email, password_hash,"
      " balance) VALUES (1, 'Demo Pembeli', 'demo@example.com', ?, 0)",
      (hash_password("demo1234"),),
  )

  count_stock = cursor.execute(
      "SELECT COUNT(*) AS cnt FROM stock_numbers"
  ).fetchone()["cnt"]
  if count_stock == 0:
    sample_stock = [
        (
            "WhatsApp",
            "Server Reguler",
            "Indonesia",
            "6281234567890",
            15000,
            "AVAILABLE",
        ),
        (
            "WhatsApp",
            "Server Standar",
            "Indonesia",
            "6285678901234",
            18000,
            "AVAILABLE",
        ),
        (
            "WhatsApp",
            "Server Reguler",
            "Malaysia",
            "60123456789",
            20000,
            "AVAILABLE",
        ),
        (
            "WhatsApp",
            "Server Standar",
            "USA",
            "12025550148",
            25000,
            "AVAILABLE",
        ),
    ]
    cursor.executemany(
        "INSERT OR IGNORE INTO stock_numbers (service, server_name, country,"
        " phone_number, price, status) VALUES (?, ?, ?, ?, ?, ?)",
        sample_stock,
    )

  conn.commit()
  conn.close()


init_db()


def get_current_user(conn):
  uid = session.get("user_id")
  if uid:
    user = conn.execute(
        "SELECT id, full_name, email, balance FROM users WHERE id = ?",
        (uid,),
    ).fetchone()
    if user:
      return dict(user), True
  demo = conn.execute(
      "SELECT id, full_name, email, balance FROM users WHERE id = 1"
  ).fetchone()
  return (
      dict(demo)
      if demo
      else {
          "id": 1,
          "full_name": "Demo Pembeli",
          "email": "demo@example.com",
          "balance": 0,
      },
      False,
  )


def hitung_bonus(amount):
  if amount >= 1000000:
    return int(amount * 0.20)
  if amount >= 500000:
    return int(amount * 0.15)
  if amount >= 300000:
    return int(amount * 0.10)
  if amount >= 100000:
    return int(amount * 0.05)
  return 0


@app.route("/")
def beranda():
  return render_template("index.html")


@app.route("/api/qris")
def get_qris_info():
  qris_path = os.path.join("static", "qris.png")
  return jsonify({
      "qris_url": "/static/qris.png",
      "file_exists": os.path.exists(qris_path),
  })


@app.route("/api/auth/register", methods=["POST"])
def register_account():
  data = request.get_json(silent=True) or {}
  full_name = (data.get("full_name") or "").strip()
  email = (data.get("email") or "").strip().lower()
  password = data.get("password") or ""
  confirm_password = data.get("confirm_password") or ""
  agreed = bool(data.get("agreed"))

  if not full_name or not email or not password:
    return (
        jsonify({"error": "Nama lengkap, email, dan password wajib diisi."}),
        400,
    )
  if len(password) < 8:
    return jsonify({"error": "Password minimal 8 karakter."}), 400
  if password != confirm_password:
    return jsonify({"error": "Ulangi password tidak cocok."}), 400
  if not agreed:
    return (
        jsonify(
            {"error": "Centang persetujuan Syarat & Ketentuan terlebih dahulu."}
        ),
        400,
    )

  conn = get_db()
  existing = conn.execute(
      "SELECT id FROM users WHERE email = ?", (email,)
  ).fetchone()
  if existing:
    conn.close()
    return jsonify({"error": "Email sudah terdaftar. Silakan login."}), 400

  cur = conn.execute(
      "INSERT INTO users (full_name, email, password_hash, balance) VALUES (?,"
      " ?, ?, 0)",
      (full_name, email, hash_password(password)),
  )
  user_id = cur.lastrowid
  conn.commit()
  conn.close()

  session["user_id"] = user_id
  return jsonify({
      "message": f"Akun {full_name} berhasil dibuat dan otomatis masuk!",
      "user": {
          "id": user_id,
          "full_name": full_name,
          "email": email,
          "balance": 0,
      },
  })


@app.route("/api/auth/login", methods=["POST"])
def login_account():
  data = request.get_json(silent=True) or {}
  email = (data.get("email") or "").strip().lower()
  password = data.get("password") or ""

  if not email or not password:
    return jsonify({"error": "Email dan password wajib diisi."}), 400

  conn = get_db()
  user = conn.execute(
      "SELECT id, full_name, email, password_hash, balance FROM users WHERE"
      " email = ?",
      (email,),
  ).fetchone()
  conn.close()

  if not user or user["password_hash"] != hash_password(password):
    return jsonify({"error": "Email atau password salah."}), 401

  session["user_id"] = user["id"]
  return jsonify({
      "message": f"Selamat datang kembali, {user['full_name']}!",
      "user": {
          "id": user["id"],
          "full_name": user["full_name"],
          "email": user["email"],
          "balance": user["balance"],
      },
  })


@app.route("/api/auth/logout", methods=["POST"])
def logout_account():
  session.pop("user_id", None)
  return jsonify({"message": "Anda telah keluar dari akun."})


@app.route("/api/state")
def get_state():
  conn = get_db()
  user, is_logged_in = get_current_user(conn)
  uid = user["id"]

  orders = conn.execute(
      "SELECT id, service, server_name, country, phone_number, price,"
      " payment_method, payer_note, otp_code, status, created_at FROM orders"
      " WHERE user_id = ? ORDER BY id DESC",
      (uid,),
  ).fetchall()
  stock = conn.execute(
      "SELECT id, service, server_name, country, phone_number, price, status"
      " FROM stock_numbers WHERE status = 'AVAILABLE' ORDER BY id ASC"
  ).fetchall()
  topups = conn.execute(
      "SELECT id, amount, unique_amount, bonus_amount, method, status,"
      " created_at FROM topups WHERE user_id = ? ORDER BY id DESC",
      (uid,),
  ).fetchall()
  conn.close()

  return jsonify({
      "user": user,
      "is_logged_in": is_logged_in,
      "orders": [dict(o) for o in orders],
      "stock": [dict(s) for s in stock],
      "topups": [dict(t) for t in topups],
  })


@app.route("/api/topup/create", methods=["POST"])
def create_topup():
  data = request.get_json(silent=True) or {}
  amount = int(data.get("amount") or 0)
  method = (data.get("method") or "QRIS").strip().upper()

  if amount < 20000:
    return jsonify({"error": "Nominal top-up minimal Rp 20.000."}), 400

  unique_code = random.randint(100, 899)
  unique_amount = amount + unique_code
  bonus_amount = hitung_bonus(amount)

  conn = get_db()
  user, _ = get_current_user(conn)
  uid = user["id"]

  cur = conn.execute(
      "INSERT INTO topups (user_id, amount, unique_amount, bonus_amount,"
      " method, status) VALUES (?, ?, ?, ?, ?, 'PENDING')",
      (uid, amount, unique_amount, bonus_amount, method),
  )
  topup_id = cur.lastrowid
  topup = conn.execute(
      "SELECT id, amount, unique_amount, bonus_amount, method, status,"
      " created_at FROM topups WHERE id = ?",
      (topup_id,),
  ).fetchone()
  conn.commit()
  conn.close()

  return jsonify({
      "message": (
          f"Transaksi Top Up #{topup_id} dibuat. Silakan scan QRIS sebesar"
          f" Rp {unique_amount:,}".replace(",", ".")
      ),
      "topup": dict(topup),
  })


@app.route("/api/topup/<int:topup_id>/confirm", methods=["POST"])
def confirm_topup(topup_id):
  conn = get_db()
  user, _ = get_current_user(conn)
  uid = user["id"]

  topup = conn.execute(
      "SELECT id, amount, bonus_amount, status FROM topups WHERE id = ? AND"
      " user_id = ?",
      (topup_id, uid),
  ).fetchone()
  if not topup:
    conn.close()
    return jsonify({"error": "Transaksi top-up tidak ditemukan."}), 404

  if topup["status"] == "SUCCESS":
    u = conn.execute("SELECT balance FROM users WHERE id = ?", (uid,)).fetchone()
    conn.close()
    return jsonify({
        "message": "Transaksi top-up ini sudah berhasil dikonfirmasi.",
        "balance": u["balance"],
    })

  if topup["status"] == "CANCELLED":
    conn.close()
    return jsonify({"error": "Transaksi top-up sudah dibatalkan."}), 400

  credit = topup["amount"] + topup["bonus_amount"]
  u = conn.execute("SELECT balance FROM users WHERE id = ?", (uid,)).fetchone()
  new_balance = (u["balance"] if u else 0) + credit

  conn.execute("UPDATE users SET balance = ? WHERE id = ?", (new_balance, uid))
  conn.execute(
      "UPDATE topups SET status = 'SUCCESS' WHERE id = ?", (topup_id,)
  )
  conn.commit()
  conn.close()

  return jsonify({
      "message": (
          f"Pembayaran dikonfirmasi! Saldo masuk Rp {credit:,}".replace(
              ",", "."
          )
      ),
      "balance": new_balance,
  })


@app.route("/api/topup/<int:topup_id>/cancel", methods=["POST"])
def cancel_topup(topup_id):
  conn = get_db()
  user, _ = get_current_user(conn)
  uid = user["id"]

  topup = conn.execute(
      "SELECT id, status FROM topups WHERE id = ? AND user_id = ?",
      (topup_id, uid),
  ).fetchone()
  if not topup:
    conn.close()
    return jsonify({"error": "Transaksi top-up tidak ditemukan."}), 404

  if topup["status"] == "PENDING":
    conn.execute(
        "UPDATE topups SET status = 'CANCELLED' WHERE id = ?", (topup_id,)
    )
    conn.commit()
  conn.close()

  return jsonify({"message": f"Pembayaran Top Up #{topup_id} dibatalkan."})


@app.route("/api/stock", methods=["GET", "POST"])
def api_stock():
  conn = get_db()
  if request.method == "POST":
    data = request.get_json(silent=True) or {}
    service = (data.get("service") or "WhatsApp").strip()
    server_name = (data.get("server_name") or "Server Reguler").strip()
    country = (data.get("country") or "Indonesia").strip()
    phone_number = (data.get("phone_number") or "").strip()
    raw_price = data.get("price")
    price = (
        int(raw_price)
        if raw_price not in (None, "")
        else HARGA_NOMOR.get(country, 15000)
    )

    if not phone_number:
      conn.close()
      return jsonify({"error": "Nomor telepon wajib diisi."}), 400
    if price <= 0:
      conn.close()
      return jsonify({"error": "Harga harus lebih dari 0."}), 400

    try:
      conn.execute(
          "INSERT INTO stock_numbers (service, server_name, country,"
          " phone_number, price, status) VALUES (?, ?, ?, ?, ?, 'AVAILABLE')",
          (service, server_name, country, phone_number, price),
      )
      conn.commit()
    except sqlite3.IntegrityError:
      conn.close()
      return jsonify({"error": "Nomor ini sudah ada di stok."}), 400

  rows = conn.execute(
      "SELECT id, service, server_name, country, phone_number, price, status"
      " FROM stock_numbers WHERE status = 'AVAILABLE' ORDER BY id ASC"
  ).fetchall()
  conn.close()
  return jsonify({"stock": [dict(r) for r in rows]})


@app.route("/api/stock/<int:stock_id>", methods=["DELETE"])
def delete_stock(stock_id):
  conn = get_db()
  conn.execute(
      "DELETE FROM stock_numbers WHERE id = ? AND status = 'AVAILABLE'",
      (stock_id,),
  )
  conn.commit()
  conn.close()
  return jsonify({"message": f"Stok #{stock_id} berhasil dihapus."})


@app.route("/api/order", methods=["POST"])
def create_order():
  data = request.get_json(silent=True) or {}
  stock_id = data.get("stock_id")
  payer_note = (data.get("payer_note") or "").strip()

  if stock_id is None:
    return jsonify({"error": "Silakan pilih nomor terlebih dahulu."}), 400

  conn = get_db()
  user, _ = get_current_user(conn)
  uid = user["id"]

  item = conn.execute(
      "SELECT id, service, server_name, country, phone_number, price, status"
      " FROM stock_numbers WHERE id = ? AND status = 'AVAILABLE'",
      (stock_id,),
  ).fetchone()
  if not item:
    conn.close()
    return (
        jsonify({"error": "Nomor tidak tersedia atau sudah dibeli."}),
        400,
    )

  price = item["price"]
  current_balance = user["balance"]
  if current_balance < price:
    conn.close()
    return jsonify({
        "error": (
            f"Saldo tidak cukup ({current_balance:,}). Silakan Top Up via QRIS"
            " terlebih dahulu."
        ).replace(",", ".")
    }), 400

  new_balance = current_balance - price
  conn.execute("UPDATE users SET balance = ? WHERE id = ?", (new_balance, uid))
  conn.execute(
      "UPDATE stock_numbers SET status = 'SOLD' WHERE id = ?", (item["id"],)
  )
  cur = conn.execute(
      "INSERT INTO orders (user_id, service, server_name, country,"
      " phone_number, price, payment_method, payer_note, otp_code, status)"
      " VALUES (?, ?, ?, ?, ?, ?, 'SALDO', ?, NULL, 'MENUNGGU_OTP')",
      (
          uid,
          item["service"],
          item["server_name"],
          item["country"],
          item["phone_number"],
          price,
          payer_note,
      ),
  )
  order_id = cur.lastrowid
  conn.commit()
  conn.close()

  return jsonify({
      "message": (
          f"Order #{order_id} untuk {item['phone_number']} berhasil! Saldo"
          " terpotong, menunggu pengiriman OTP."
      ),
      "balance": new_balance,
  })


@app.route("/api/order/<int:order_id>/otp", methods=["POST"])
def send_otp(order_id):
  data = request.get_json(silent=True) or {}
  custom_otp = (data.get("otp_code") or "").strip()

  conn = get_db()
  order = conn.execute(
      "SELECT id, phone_number, otp_code, status FROM orders WHERE id = ?",
      (order_id,),
  ).fetchone()
  if not order:
    conn.close()
    return jsonify({"error": "Pesanan tidak ditemukan."}), 404

  otp_code = (
      custom_otp or order["otp_code"] or f"{random.randint(100000, 999999)}"
  )
  conn.execute(
      "UPDATE orders SET otp_code = ?, status = 'TERKIRIM' WHERE id = ?",
      (otp_code, order_id),
  )
  conn.commit()
  conn.close()

  return jsonify({
      "message": f"Kode OTP untuk {order['phone_number']} dikirim: {otp_code}",
      "otp_code": otp_code,
      "status": "TERKIRIM",
  })


if __name__ == "__main__":
  port = int(os.environ.get("PORT", 5000))
  app.run(host="0.0.0.0", port=port, debug=True)
import os, json, hmac, hashlib, secrets, sqlite3, time, urllib.request, urllib.error
from datetime import datetime, date
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DATABASE_PATH", str(BASE.parent / "morchid.db")))
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-this-secret")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

app = FastAPI(title="MORCHID AI", version="0.1.0", description="Hotel marketplace MVP with AI travel assistance")
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'guest',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS hotels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER REFERENCES users(id),
            name TEXT NOT NULL, city TEXT NOT NULL, country TEXT NOT NULL,
            description TEXT NOT NULL, price REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD', rating REAL NOT NULL DEFAULT 0,
            image TEXT NOT NULL DEFAULT '', amenities TEXT NOT NULL DEFAULT '[]',
            max_guests INTEGER NOT NULL DEFAULT 2, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hotel_id INTEGER NOT NULL REFERENCES hotels(id),
            guest_id INTEGER NOT NULL REFERENCES users(id),
            check_in TEXT NOT NULL, check_out TEXT NOT NULL,
            guests INTEGER NOT NULL, total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'requested',
            created_at TEXT NOT NULL
        );
        """)
        count = c.execute("SELECT COUNT(*) FROM hotels").fetchone()[0]
        if count == 0:
            samples = [
                ("Atlas Ocean Retreat", "Agadir", "Morocco", "A calm coastal stay with ocean views, a pool and easy beach access.", 92, "USD", 4.8, "https://images.unsplash.com/photo-1571896349842-33c89424de2d?w=1200", ["Pool","Wi-Fi","Breakfast","Beach"], 3),
                ("Riad Jardin Secret", "Marrakech", "Morocco", "A characterful riad with a courtyard, rooftop terrace and warm hospitality.", 78, "USD", 4.7, "https://images.unsplash.com/photo-1611892440504-42a792e24d32?w=1200", ["Rooftop","Wi-Fi","Breakfast","Courtyard"], 2),
                ("Azure City Suites", "Lisbon", "Portugal", "Contemporary suites close to dining, culture and public transport.", 125, "USD", 4.6, "https://images.unsplash.com/photo-1566073771259-6a8506099945?w=1200", ["Wi-Fi","Gym","Kitchen","City view"], 4),
                ("Alpine Glass Lodge", "Zermatt", "Switzerland", "A mountain escape with panoramic views and a peaceful atmosphere.", 210, "USD", 4.9, "https://images.unsplash.com/photo-1518732714860-b62714ce0c59?w=1200", ["Mountain view","Spa","Breakfast","Wi-Fi"], 2),
                ("Palm Garden Resort", "Dubai", "United Arab Emirates", "A resort-style base with spacious rooms and family-friendly facilities.", 165, "USD", 4.5, "https://images.unsplash.com/photo-1582719508461-905c673771fd?w=1200", ["Pool","Spa","Kids club","Wi-Fi"], 5),
                ("Kyoto Lantern House", "Kyoto", "Japan", "A serene boutique stay inspired by traditional Japanese design.", 138, "USD", 4.8, "https://images.unsplash.com/photo-1542314831-068cd1dbfeeb?w=1200", ["Garden","Tea room","Wi-Fi","Transit"], 2)
            ]
            c.executemany("""INSERT INTO hotels(owner_id,name,city,country,description,price,currency,rating,image,amenities,max_guests,created_at)
                VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?)""",
                [(n,ci,co,de,p,cu,r,im,json.dumps(am),mg,datetime.utcnow().isoformat()) for n,ci,co,de,p,cu,r,im,am,mg in samples])

init_db()

def pw_hash(password: str, salt: Optional[str] = None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
    return f"{salt}${digest}"

def pw_verify(password, stored):
    try:
        salt, expected = stored.split("$", 1)
        return hmac.compare_digest(pw_hash(password, salt).split("$",1)[1], expected)
    except Exception:
        return False

def make_token(user_id: int):
    payload = f"{user_id}.{int(time.time()) + 60*60*24*7}"
    sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"

def current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please sign in")
    token = authorization[7:]
    try:
        uid, expiry, sig = token.split(".")
        payload = f"{uid}.{expiry}"
        expected = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected) or int(expiry) < time.time():
            raise ValueError()
        with db() as c:
            row = c.execute("SELECT id,name,email,role FROM users WHERE id=?", (int(uid),)).fetchone()
        if not row: raise ValueError()
        return dict(row)
    except Exception:
        raise HTTPException(401, "Session expired. Please sign in again.")

def hotel_dict(row):
    d = dict(row)
    d["amenities"] = json.loads(d.get("amenities") or "[]")
    return d

class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str
    password: str = Field(min_length=8, max_length=128)
    role: str = "guest"

class LoginIn(BaseModel):
    email: str
    password: str

class HotelIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    city: str = Field(min_length=2, max_length=80)
    country: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=20, max_length=2000)
    price: float = Field(gt=0, le=100000)
    currency: str = "USD"
    image: str = ""
    amenities: list[str] = Field(default_factory=list)
    max_guests: int = Field(default=2, ge=1, le=20)

class BookingIn(BaseModel):
    hotel_id: int
    check_in: str
    check_out: str
    guests: int = Field(ge=1, le=20)

class AIIn(BaseModel):
    message: str = Field(min_length=2, max_length=2000)
    budget: Optional[float] = None
    destination: Optional[str] = None
    guests: Optional[int] = None

def ai_response(system_prompt, user_prompt):
    if OPENAI_API_KEY:
        body = json.dumps({
            "model": OPENAI_MODEL,
            "messages": [{"role":"system","content":system_prompt},{"role":"user","content":user_prompt}],
            "temperature": 0.6
        }).encode()
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions", data=body,
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type":"application/json"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=25) as res:
                data = json.loads(res.read().decode())
                return data["choices"][0]["message"]["content"], "openai"
        except Exception:
            pass
    return None, "fallback"

def get_hotels(q="", city="", max_price=None):
    with db() as c:
        rows = c.execute("SELECT * FROM hotels ORDER BY rating DESC, id DESC").fetchall()
    result = [hotel_dict(r) for r in rows]
    if q:
        ql=q.lower()
        result=[h for h in result if ql in (h["name"]+" "+h["city"]+" "+h["country"]+" "+h["description"]).lower()]
    if city:
        cl=city.lower()
        result=[h for h in result if cl in h["city"].lower() or cl in h["country"].lower()]
    if max_price is not None:
        result=[h for h in result if h["price"] <= max_price]
    return result

@app.get("/")
def home():
    return FileResponse(BASE / "static" / "index.html")

@app.get("/api/health")
def health():
    return {"status":"ok","app":"MORCHID AI","ai_enabled":bool(OPENAI_API_KEY)}

@app.post("/api/auth/register")
def register(data: RegisterIn):
    role = data.role if data.role in ("guest","partner") else "guest"
    with db() as c:
        try:
            cur = c.execute("INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)",
                (data.name.strip(), data.email.lower().strip(), pw_hash(data.password), role, datetime.utcnow().isoformat()))
            uid=cur.lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "An account with this email already exists")
    return {"token":make_token(uid),"user":{"id":uid,"name":data.name,"email":data.email.lower(),"role":role}}

@app.post("/api/auth/login")
def login(data: LoginIn):
    with db() as c:
        row=c.execute("SELECT * FROM users WHERE email=?", (data.email.lower().strip(),)).fetchone()
    if not row or not pw_verify(data.password,row["password_hash"]):
        raise HTTPException(401,"Incorrect email or password")
    return {"token":make_token(row["id"]),"user":{"id":row["id"],"name":row["name"],"email":row["email"],"role":row["role"]}}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return user

@app.get("/api/hotels")
def hotels(q: str="", city: str="", max_price: Optional[float]=None):
    return get_hotels(q,city,max_price)

@app.get("/api/hotels/{hotel_id}")
def hotel_detail(hotel_id:int):
    with db() as c:
        row=c.execute("SELECT * FROM hotels WHERE id=?", (hotel_id,)).fetchone()
    if not row: raise HTTPException(404,"Hotel not found")
    return hotel_dict(row)

@app.post("/api/hotels")
def create_hotel(data: HotelIn, user=Depends(current_user)):
    if user["role"] != "partner":
        raise HTTPException(403,"Partner account required")
    with db() as c:
        cur=c.execute("""INSERT INTO hotels(owner_id,name,city,country,description,price,currency,rating,image,amenities,max_guests,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (user["id"],data.name,data.city,data.country,data.description,data.price,data.currency.upper()[:3],
             0,data.image,json.dumps(data.amenities[:20]),data.max_guests,datetime.utcnow().isoformat()))
        hid=cur.lastrowid
    return {"id":hid,"message":"Property submitted. Verify ownership before publishing."}

@app.get("/api/partner/hotels")
def partner_hotels(user=Depends(current_user)):
    if user["role"]!="partner": raise HTTPException(403,"Partner account required")
    with db() as c:
        rows=c.execute("SELECT * FROM hotels WHERE owner_id=? ORDER BY id DESC",(user["id"],)).fetchall()
    return [hotel_dict(r) for r in rows]

@app.get("/api/partner/bookings")
def partner_bookings(user=Depends(current_user)):
    if user["role"]!="partner": raise HTTPException(403,"Partner account required")
    with db() as c:
        rows=c.execute("""SELECT b.*,h.name AS hotel_name,u.name AS guest_name,u.email AS guest_email
            FROM bookings b JOIN hotels h ON h.id=b.hotel_id JOIN users u ON u.id=b.guest_id
            WHERE h.owner_id=? ORDER BY b.id DESC""",(user["id"],)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/bookings")
def create_booking(data: BookingIn,user=Depends(current_user)):
    try:
        start=date.fromisoformat(data.check_in); end=date.fromisoformat(data.check_out)
    except ValueError: raise HTTPException(400,"Use YYYY-MM-DD dates")
    if start < date.today() or end <= start: raise HTTPException(400,"Choose valid future dates")
    with db() as c:
        h=c.execute("SELECT * FROM hotels WHERE id=?",(data.hotel_id,)).fetchone()
        if not h: raise HTTPException(404,"Hotel not found")
        if data.guests > h["max_guests"]: raise HTTPException(400,"Guest count exceeds this property's listed capacity")
        nights=(end-start).days
        total=round(h["price"]*nights,2)
        cur=c.execute("""INSERT INTO bookings(hotel_id,guest_id,check_in,check_out,guests,total,status,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",(data.hotel_id,user["id"],start.isoformat(),end.isoformat(),data.guests,total,"requested",datetime.utcnow().isoformat()))
        bid=cur.lastrowid
    return {"id":bid,"status":"requested","total":total,"currency":h["currency"],"message":"Booking request submitted. It is not confirmed until the property verifies it."}

@app.get("/api/my-bookings")
def my_bookings(user=Depends(current_user)):
    with db() as c:
        rows=c.execute("""SELECT b.*,h.name AS hotel_name,h.city,h.country FROM bookings b
            JOIN hotels h ON h.id=b.hotel_id WHERE b.guest_id=? ORDER BY b.id DESC""",(user["id"],)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/ai/assistant")
def assistant(data: AIIn):
    hotels = get_hotels(data.destination or data.message)
    if not hotels: hotels = get_hotels()
    picks = hotels[:3]
    context = json.dumps([{"name":h["name"],"city":h["city"],"country":h["country"],"price_per_night":h["price"],"currency":h["currency"],"rating":h["rating"],"amenities":h["amenities"]} for h in picks])
    prompt = f"Traveler request: {data.message}. Destination: {data.destination or 'not specified'}. Budget per night: {data.budget or 'not specified'}. Guests: {data.guests or 'not specified'}. Candidate demo properties: {context}. Give useful travel advice, clearly say prices and listings are demo data, and do not claim availability."
    answer, provider = ai_response(
        "You are MORCHID's careful AI travel concierge. Be concise, practical, friendly. Never invent availability, confirmed reservations, live prices, or visa rules. Ask for missing constraints when necessary.",
        prompt)
    if not answer:
        lines=["I’m your MORCHID travel assistant. I can help narrow down a stay and plan your trip.",
               "Based on the current demo catalogue, here are a few places to explore:"]
        for h in picks:
            lines.append(f"• {h['name']} — {h['city']}, {h['country']} — from {h['price']} {h['currency']} per night (sample price).")
        lines.append("Tell me your destination, dates, number of guests and approximate nightly budget. These sample listings do not show live availability.")
        answer="\n".join(lines)
    return {"answer":answer,"provider":provider,"suggestions":[{"id":h["id"],"name":h["name"],"city":h["city"],"price":h["price"],"currency":h["currency"],"image":h["image"]} for h in picks]}

@app.post("/api/ai/recommend")
def recommend(data: AIIn):
    hotels=get_hotels(data.destination or "")
    if data.budget: hotels=[h for h in hotels if h["price"] <= data.budget] or hotels
    hotels=sorted(hotels,key=lambda h:(h["rating"],-h["price"]),reverse=True)[:5]
    return {"recommendations":[{"id":h["id"],"name":h["name"],"city":h["city"],"country":h["country"],"price":h["price"],"currency":h["currency"],"rating":h["rating"],"reason":"Matched the destination/budget filters where possible; verify dates and availability directly."} for h in hotels]}


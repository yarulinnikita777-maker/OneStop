import asyncio, base64, binascii, hashlib, hmac, os, re, secrets, struct, time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Literal
from app.auction_rules import extend_auction_if_needed
from app.escrow_registry import validate_escrow_registration, ESCROW_CONTRACT_VERSION
from app.ton_escrow_verifier import verify_recovery_recipient_transfer
from app.posthog_monitoring import capture_exception
from urllib.parse import parse_qsl, quote
from fastapi import FastAPI, HTTPException, Header, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import String, Integer, BigInteger, DateTime, Numeric, LargeBinary, select, text, update, inspect as sa_inspect, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
import pytesseract
import io
register_heif_opener()

database_url=os.getenv("DATABASE_URL","sqlite+aiosqlite:///./auction.db")
if database_url.startswith("postgres://"):
 database_url="postgresql+asyncpg://"+database_url[len("postgres://"):]
elif database_url.startswith("postgresql://"):
 database_url="postgresql+asyncpg://"+database_url[len("postgresql://"):]
database_url=database_url.replace("channel_binding=require&","").replace("?channel_binding=require","").replace("&channel_binding=require","").replace("sslmode=require","ssl=require")
database_url += ('&' if '?' in database_url else '?') + 'prepared_statement_cache_size=0'
engine=create_async_engine(database_url,pool_pre_ping=True,connect_args={'statement_cache_size':0})
Session=async_sessionmaker(engine,expire_on_commit=False)
class Base(DeclarativeBase): pass

class DealEscrowRegistration(BaseModel):
 network:Literal["testnet"]="testnet"
 contract_address:str=Field(min_length=20,max_length=128)
 jetton_master_address:str=Field(min_length=20,max_length=128)
 jetton_wallet_address:str=Field(min_length=20,max_length=128)
 buyer_address:str=Field(min_length=20,max_length=128)
 seller_address:str=Field(min_length=20,max_length=128)
 amount_atomic:int=Field(gt=0,lt=2**120)
 funding_query_id:int=Field(gt=0,lt=2**64)
 funding_expires_at:int=Field(gt=0,lt=2**32)
 contract_version:str=Field(default=ESCROW_CONTRACT_VERSION,max_length=64)

class RecoveryVerificationRequest(BaseModel):
 trace_id:str=Field(min_length=64,max_length=64)
 operation_id:int=Field(gt=0,lt=2**64)
 amount_atomic:int=Field(gt=0,lt=2**120)
 nonce:int=Field(gt=0,lt=2**64)
 expires_at:int=Field(gt=0,lt=2**32)

class Auction(Base):
 __tablename__="auctions"
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 title:Mapped[str]=mapped_column(String(140)); description:Mapped[str]=mapped_column(String(4000),default="")
 image_url:Mapped[str]=mapped_column(String(1000),default=""); category:Mapped[str]=mapped_column(String(60),default="Other")
 seller_id:Mapped[int]=mapped_column(Integer); start_price:Mapped[Decimal]=mapped_column(Numeric(36,18))
 current_price:Mapped[Decimal]=mapped_column(Numeric(36,18)); currency:Mapped[str]=mapped_column(String(12),default="USDT")
 ends_at:Mapped[datetime]=mapped_column(DateTime(timezone=True)); status:Mapped[str]=mapped_column(String(20),default="active")
 sniping_extensions:Mapped[int]=mapped_column(Integer,default=0)
 country:Mapped[Optional[str]]=mapped_column(String(100),nullable=True)
 city:Mapped[Optional[str]]=mapped_column(String(120),nullable=True)
 address:Mapped[Optional[str]]=mapped_column(String(240),nullable=True)
 placement_status:Mapped[str]=mapped_column(String(24),default="not_required")
 placement_fee_usdt:Mapped[Decimal]=mapped_column(Numeric(18,6),default=Decimal("0"))
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class PlacementPayment(Base):
 __tablename__="placement_payments"
 __table_args__=(UniqueConstraint("memo",name="uq_placement_payments_memo"),UniqueConstraint("tx_hash",name="uq_placement_payments_tx_hash"))
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 auction_id:Mapped[int]=mapped_column(Integer,index=True)
 seller_id:Mapped[int]=mapped_column(Integer,index=True)
 memo:Mapped[str]=mapped_column(String(120))
 fee_usdt:Mapped[Decimal]=mapped_column(Numeric(18,6))
 status:Mapped[str]=mapped_column(String(24),default="pending")
 tx_hash:Mapped[Optional[str]]=mapped_column(String(128),nullable=True)
 payer_address:Mapped[Optional[str]]=mapped_column(String(128),nullable=True)
 payer_jetton_wallet:Mapped[Optional[str]]=mapped_column(String(128),nullable=True)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
 expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
 paid_at:Mapped[Optional[datetime]]=mapped_column(DateTime(timezone=True),nullable=True)
class Bid(Base):
 __tablename__="bids"
 id:Mapped[int]=mapped_column(Integer,primary_key=True); auction_id:Mapped[int]=mapped_column(Integer,index=True)
 bidder_id:Mapped[int]=mapped_column(Integer); amount:Mapped[Decimal]=mapped_column(Numeric(36,18))
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class AuctionDeal(Base):
 __tablename__="auction_deals"
 __table_args__=(UniqueConstraint("auction_id",name="uq_auction_deals_auction_id"),)
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 auction_id:Mapped[int]=mapped_column(Integer,index=True)
 buyer_id:Mapped[int]=mapped_column(Integer,index=True)
 seller_id:Mapped[int]=mapped_column(Integer,index=True)
 amount:Mapped[Decimal]=mapped_column(Numeric(36,18))
 currency:Mapped[str]=mapped_column(String(12))
 status:Mapped[str]=mapped_column(String(32),default="winner_selected")
 payment_status:Mapped[str]=mapped_column(String(24),default="not_started")
 payment_tx_hash:Mapped[Optional[str]]=mapped_column(String(128),nullable=True)
 payment_network:Mapped[Optional[str]]=mapped_column(String(24),nullable=True)
 dispute_reason:Mapped[Optional[str]]=mapped_column(String(500),nullable=True)
 delivery_method:Mapped[Optional[str]]=mapped_column(String(80),nullable=True)
 delivery_cost:Mapped[Optional[str]]=mapped_column(String(40),nullable=True)
 delivery_notes:Mapped[Optional[str]]=mapped_column(String(500),nullable=True)
 tracking_reference:Mapped[Optional[str]]=mapped_column(String(120),nullable=True)
 delivery_accepted_buyer:Mapped[bool]=mapped_column(Integer,default=0)
 delivery_accepted_seller:Mapped[bool]=mapped_column(Integer,default=0)
 cancellation_requested_by:Mapped[Optional[int]]=mapped_column(Integer,nullable=True)
 cancellation_reason:Mapped[Optional[str]]=mapped_column(String(500),nullable=True)
 shipped_at:Mapped[Optional[datetime]]=mapped_column(DateTime(timezone=True),nullable=True)
 received_at:Mapped[Optional[datetime]]=mapped_column(DateTime(timezone=True),nullable=True)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
 updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class DealMessage(Base):
 __tablename__="deal_messages"
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 deal_id:Mapped[int]=mapped_column(Integer,index=True)
 sender_id:Mapped[int]=mapped_column(Integer,index=True)
 body:Mapped[str]=mapped_column(String(1000))
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class DealReview(Base):
 __tablename__="deal_reviews"
 __table_args__=(UniqueConstraint("deal_id","reviewer_id",name="uq_deal_review_reviewer"),)
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 deal_id:Mapped[int]=mapped_column(Integer,index=True)
 reviewer_id:Mapped[int]=mapped_column(Integer,index=True)
 reviewee_id:Mapped[int]=mapped_column(Integer,index=True)
 rating:Mapped[int]=mapped_column(Integer)
 comment:Mapped[str]=mapped_column(String(500),default="")
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class DealEvent(Base):
 __tablename__="deal_events"
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 deal_id:Mapped[int]=mapped_column(Integer,index=True)
 actor_id:Mapped[Optional[int]]=mapped_column(Integer,nullable=True)
 event_type:Mapped[str]=mapped_column(String(40))
 details:Mapped[str]=mapped_column(String(500),default="")
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))

class DealEvidence(Base):
 __tablename__="deal_evidence"
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 deal_id:Mapped[int]=mapped_column(Integer,index=True)
 uploader_id:Mapped[int]=mapped_column(Integer,index=True)
 filename:Mapped[str]=mapped_column(String(180))
 content_type:Mapped[str]=mapped_column(String(80))
 data:Mapped[bytes]=mapped_column(LargeBinary)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class FinanceLedger(Base):
 __tablename__="finance_ledger"
 __table_args__=(UniqueConstraint("source_key",name="uq_finance_ledger_source"),)
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 source_key:Mapped[str]=mapped_column(String(180),index=True)
 entry_type:Mapped[str]=mapped_column(String(40))
 amount:Mapped[Decimal]=mapped_column(Numeric(24,8))
 currency:Mapped[str]=mapped_column(String(12))
 status:Mapped[str]=mapped_column(String(24),default="accrued")
 reference_id:Mapped[int]=mapped_column(Integer,index=True)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))


class DealEscrow(Base):
 __tablename__="deal_escrows"
 __table_args__=(
  UniqueConstraint("deal_id",name="uq_deal_escrows_deal_id"),
  UniqueConstraint("contract_address",name="uq_deal_escrows_contract_address"),
  UniqueConstraint("jetton_wallet_address",name="uq_deal_escrows_jetton_wallet_address"),
  UniqueConstraint("funding_query_id",name="uq_deal_escrows_funding_query_id"),
 )
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 deal_id:Mapped[int]=mapped_column(Integer,index=True)
 network:Mapped[str]=mapped_column(String(12),default="testnet")
 contract_address:Mapped[str]=mapped_column(String(128))
 jetton_master_address:Mapped[str]=mapped_column(String(128))
 jetton_wallet_address:Mapped[str]=mapped_column(String(128))
 buyer_address:Mapped[str]=mapped_column(String(128))
 seller_address:Mapped[str]=mapped_column(String(128))
 amount_atomic:Mapped[Decimal]=mapped_column(Numeric(36,0))
 funding_query_id:Mapped[int]=mapped_column(BigInteger)
 funding_expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
 contract_version:Mapped[str]=mapped_column(String(64))
 registration_status:Mapped[str]=mapped_column(String(24),default="unverified")
 created_by:Mapped[int]=mapped_column(Integer)
 last_verified_at:Mapped[Optional[datetime]]=mapped_column(DateTime(timezone=True),nullable=True)
 last_trace_id:Mapped[Optional[str]]=mapped_column(String(128),nullable=True)
 last_transaction_hash:Mapped[Optional[str]]=mapped_column(String(128),nullable=True)
 last_error:Mapped[Optional[str]]=mapped_column(String(300),nullable=True)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
 updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))


class AuctionReport(Base):
 __tablename__="auction_reports"
 __table_args__=(UniqueConstraint("auction_id","reporter_id",name="uq_auction_reporter"),)
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 auction_id:Mapped[int]=mapped_column(Integer,index=True)
 reporter_id:Mapped[int]=mapped_column(Integer,index=True)
 reason:Mapped[str]=mapped_column(String(500))
 status:Mapped[str]=mapped_column(String(24),default="open")
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))

class ProductImage(Base):
 __tablename__="product_images"
 id:Mapped[int]=mapped_column(Integer,primary_key=True)
 content_type:Mapped[str]=mapped_column(String(40),default="image/webp")
 data:Mapped[bytes]=mapped_column(LargeBinary)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
@asynccontextmanager
async def lifespan(app):
 async with engine.begin() as conn:
  await conn.run_sync(ProductImage.__table__.create, checkfirst=True)
  await conn.run_sync(PlacementPayment.__table__.create, checkfirst=True)
  def migrate_placement_payment_columns(sync_conn):
   existing={column["name"] for column in sa_inspect(sync_conn).get_columns("placement_payments")}
   if "payer_jetton_wallet" not in existing: sync_conn.execute(text("ALTER TABLE placement_payments ADD COLUMN payer_jetton_wallet VARCHAR(128)"))
  await conn.run_sync(migrate_placement_payment_columns)
  await conn.run_sync(AuctionDeal.__table__.create, checkfirst=True)
  await conn.run_sync(DealMessage.__table__.create, checkfirst=True)
  await conn.run_sync(DealEvent.__table__.create, checkfirst=True)
  await conn.run_sync(DealReview.__table__.create, checkfirst=True)
  await conn.run_sync(DealEvidence.__table__.create, checkfirst=True)
  await conn.run_sync(FinanceLedger.__table__.create, checkfirst=True)
  await conn.run_sync(AuctionReport.__table__.create, checkfirst=True)
  def migrate_deal_columns(sync_conn):
   existing={column["name"] for column in sa_inspect(sync_conn).get_columns("auction_deals")}
   additions={"delivery_method":"VARCHAR(80)","delivery_cost":"VARCHAR(40)","delivery_notes":"VARCHAR(500)","tracking_reference":"VARCHAR(120)","delivery_accepted_buyer":"INTEGER NOT NULL DEFAULT 0","delivery_accepted_seller":"INTEGER NOT NULL DEFAULT 0","cancellation_requested_by":"INTEGER","cancellation_reason":"VARCHAR(500)","shipped_at":"TIMESTAMP","received_at":"TIMESTAMP","payment_status":"VARCHAR(24) NOT NULL DEFAULT 'not_started'","payment_tx_hash":"VARCHAR(128)","payment_network":"VARCHAR(24)"}
   for name,definition in additions.items():
    if name not in existing: sync_conn.execute(text(f"ALTER TABLE auction_deals ADD COLUMN {name} {definition}"))
  await conn.run_sync(migrate_deal_columns)
  def migrate_location_columns(sync_conn):
   existing={column["name"] for column in sa_inspect(sync_conn).get_columns("auctions")}
   for name,size in (("country",100),("city",120),("address",240)):
    if name not in existing:
     sync_conn.execute(text(f"ALTER TABLE auctions ADD COLUMN {name} VARCHAR({size})"))
  await conn.run_sync(migrate_location_columns)
  def migrate_auction_sniping_column(sync_conn):
   existing={column["name"] for column in sa_inspect(sync_conn).get_columns("auctions")}
   if "sniping_extensions" not in existing: sync_conn.execute(text("ALTER TABLE auctions ADD COLUMN sniping_extensions INTEGER NOT NULL DEFAULT 0"))
  await conn.run_sync(migrate_auction_sniping_column)
  await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_bids_bidder_created_at ON bids (bidder_id, created_at)"))
  # Add paid-placement metadata without changing existing listing statuses.
  def migrate_placement_columns(sync_conn):
   existing={column["name"] for column in sa_inspect(sync_conn).get_columns("auctions")}
   if "placement_status" not in existing: sync_conn.execute(text("ALTER TABLE auctions ADD COLUMN placement_status VARCHAR(24) NOT NULL DEFAULT 'not_required'"))
   if "placement_fee_usdt" not in existing: sync_conn.execute(text("ALTER TABLE auctions ADD COLUMN placement_fee_usdt NUMERIC(18,6) NOT NULL DEFAULT 0"))
  await conn.run_sync(migrate_placement_columns)
 async with Session() as session:
  existing_deals=(await session.execute(select(AuctionDeal))).scalars().all()
  for deal in existing_deals:
   event=(await session.execute(select(DealEvent).where(DealEvent.deal_id==deal.id).limit(1))).scalar_one_or_none()
   if not event:
    session.add(DealEvent(deal_id=deal.id,actor_id=None,event_type="deal_created",details="Deal opened"))
  if existing_deals:
   await session.commit()
 # One-time-on-start safety sweep: hide active listings that already contain
 # direct-contact text or text detected in their uploaded product photos.
 async with Session() as session:
  active=(await session.execute(select(Auction).where(Auction.status=="active"))).scalars().all()
  quarantined=0
  for listing in active:
   fields=[listing.title,listing.description,listing.country or "",listing.city or "",listing.address or "",listing.image_url or ""]
   blocked=any(contains_off_platform_contact(value) for value in fields)
   if not blocked:
    match=re.search(r"/api/uploads/(\d+)",listing.image_url or "")
    if match:
     asset=await session.get(ProductImage,int(match.group(1)))
     if asset:
      try:
       photo=Image.open(io.BytesIO(asset.data))
       blocked=image_contains_off_platform_contact(photo)
      except HTTPException:
       raise
      except Exception as exc:
       print(f"Existing listing image scan failed for auction {listing.id}: {type(exc).__name__}")
       blocked=True
   if blocked:
    listing.status="blocked"
    quarantined+=1
  if quarantined:
   await session.commit()
   print(f"Privacy sweep quarantined {quarantined} existing auction listings")
 token=os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
 webhook_secret=os.getenv("WEBHOOK_SECRET")
 if token and webhook_secret:
  try:
   webhook_url=os.getenv("WEBHOOK_URL",os.getenv("RENDER_EXTERNAL_URL","https://onestop-auction-api.onrender.com").rstrip("/")+"/telegram/webhook")
   async with httpx.AsyncClient(timeout=10) as client:
    info=await client.get(f"https://api.telegram.org/bot{token}/getWebhookInfo")
    info.raise_for_status()
    current_url=info.json().get("result",{}).get("url","")
    # Always re-apply the secret token, even when the URL is unchanged.
    # getWebhookInfo does not expose whether Telegram has the secret_token
    # configured, so URL-only comparison can leave the webhook rejecting every
    # update with HTTP 403 after a prior setWebhook without secret_token.
    result=await client.post(f"https://api.telegram.org/bot{token}/setWebhook",json={"url":webhook_url,"secret_token":webhook_secret,"allowed_updates":["message"]})
    result.raise_for_status()
    if not result.json().get("ok"):
     raise RuntimeError("Telegram setWebhook rejected")
    print("Telegram webhook configured with secret token")
    menu_result=await client.post(f"https://api.telegram.org/bot{token}/setChatMenuButton",json={"menu_button":{"type":"web_app","text":"Open Auction","web_app":{"url":os.getenv("WEBAPP_URL","https://onestop-auction-mini-app-production.up.railway.app")}}})
    menu_result.raise_for_status()
    commands_result=await client.post(
     f"https://api.telegram.org/bot{token}/setMyCommands",
     json={"commands":[
      {"command":"start","description":"Open OneStop Auction"},
      {"command":"auctions","description":"Open the auction marketplace"},
      {"command":"help","description":"Show bot commands"},
      {"command":"myid","description":"Show your Telegram ID for admin setup"}
     ]}
    )
    commands_result.raise_for_status()
    print("Telegram bot commands configured")
    print("Telegram Mini App menu button configured")
  except Exception as exc:
   # Never log exception text from Telegram API URLs: they contain the bot token.
   print(f"Telegram webhook setup deferred: {type(exc).__name__}")
 worker=asyncio.create_task(expiry_worker())
 yield
 worker.cancel()
 try:
  await worker
 except asyncio.CancelledError:
  pass
 await engine.dispose()
app=FastAPI(title="OneStop Auction API",version="0.2.0",lifespan=lifespan)

def configured_cors_origins() -> list[str]:
 configured=os.getenv("CORS_ORIGINS","").strip()
 if not configured:
  configured=os.getenv("WEBAPP_URL","https://onestop-auction-mini-app-production.up.railway.app")
 origins=[origin.strip().rstrip("/") for origin in configured.split(",") if origin.strip()]
 if not origins or "*" in origins:
  raise RuntimeError("CORS_ORIGINS must be an explicit origin allowlist when credentials are enabled")
 return origins
app.add_middleware(CORSMiddleware,allow_origins=configured_cors_origins(),allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
@app.middleware("http")
async def posthog_exception_monitoring(request: Request, call_next):
 try:
  return await call_next(request)
 except Exception as exc:
  # Report asynchronously so telemetry never delays or changes the API response.
  asyncio.create_task(capture_exception(exc, path=request.url.path, method=request.method))
  raise
class AuctionCreate(BaseModel):
 title:str=Field(min_length=3,max_length=140); description:str=Field(default="",max_length=4000)
 image_url:str=""; category:Literal['jobs','auto_parts','cars','electronics','services','rentals','clothing','antiques','other','business','real_estate','land','company_shares']='electronics'; start_price:Decimal=Field(gt=0); currency:Literal['USDT','TON','BTC','ETH']='USDT'
 country:str=Field(min_length=2,max_length=100); city:str=Field(min_length=2,max_length=120); address:Optional[str]=Field(default=None,max_length=240)
 duration_hours:int=Field(default=24,ge=1,le=168)
class BidCreate(BaseModel): amount:Decimal=Field(gt=0)
def contains_off_platform_contact(value:str):
 # Normalize common obfuscation before checking. This is intentionally strict:
 # listings must not contain personal handles, phone numbers, email or off-platform routes.
 text_value=(value or "").replace("\u200b","").replace("\u200c","").replace("\u200d","").replace("\ufeff","")
 compact=re.sub(r"[\s().-]","",text_value)
 patterns=[
  r"[A-Z0-9._%+-]+\s*@\s*[A-Z0-9.-]+\s*\.\s*[A-Z]{2,}",
  r"(?:https?://|www\.)\S+",
  r"(?i)\b(?:t\.me|telegram|whatsapp|wa\.me|viber|signal|wechat|line\.me|instagram|facebook|discord|snapchat|tiktok|vk\.com|x\.com)\b",
  r"(?i)(?:^|[^\w])@[a-z0-9_.]{3,}",
  r"(?i)\b(?:username|user\s*name|nickname|nick|никнейм|ник|телефон|тел\.?|номер|почта|email|e-mail|mail|контакт|связ(?:ь|аться)|ватсап|телеграм|инстаграм|вотсап)\b",
  r"(?<!\w)\+?\d[\d\s().-]{6,}\d(?!\w)",
  r"(?i)\b(?:telegram|whatsapp|instagram|discord|wechat|viber|signal|tiktok|facebook|vk)\s*[:=@]\s*[a-z0-9_.-]{3,}",
 ]
 return any(re.search(pattern,text_value) for pattern in patterns) or bool(re.search(r"^\+?\d{8,}$",compact))


def image_contains_off_platform_contact(image):
 # OCR runs before an image is stored and before existing active listings are published.
 try:
  extracted=pytesseract.image_to_string(image,lang="eng+rus",config="--psm 11")
 except Exception as exc:
  print(f"Image OCR failed closed: {type(exc).__name__}")
  raise HTTPException(503,"Image privacy scan is temporarily unavailable. Please try again later.")
 return contains_off_platform_contact(extracted)

def telegram_user(init_data:Optional[str]):
 token=os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
 if not init_data or not token:
  print("Telegram auth rejected: missing init_data or bot token; init_data_present=", bool(init_data), "token_present=", bool(token))
  raise HTTPException(401,"Valid Telegram Mini App session required")
 try:
  pairs=dict(parse_qsl(init_data,keep_blank_values=True))
  received=pairs.pop("hash",None)
  # Keep every field except hash in the bot-token HMAC check string.
  # Telegram's signature field is excluded only from the separate third-party Ed25519 check.
  if not received:
   raise ValueError("missing_hash")
  auth_date=int(pairs.get("auth_date","0"))
  age=int(time.time()-auth_date)
  if age>86400 or age < -60:
   raise ValueError(f"auth_date_out_of_range:{age}")
  check="\n".join(f"{k}={v}" for k,v in sorted(pairs.items()))
  secret=hmac.new(token.encode(),b"WebAppData",hashlib.sha256).digest()
  expected=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
  if not hmac.compare_digest(expected,received):
   raise ValueError("hmac_mismatch")
  import json
  user=json.loads(pairs["user"])
  return int(user["id"])
 except Exception as exc:
  # Never log initData, the hash, user data, or the bot token.
  print("Telegram auth rejected:", str(exc), "keys=", sorted(k for k in pairs) if "pairs" in locals() else [], "hash_present=", bool(received) if "received" in locals() else False, "hash_length=", len(received) if "received" in locals() and received else 0)
  raise HTTPException(401,"Invalid or expired Telegram session")
async def notify_telegram(user_id:int,message:str):
 token=os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
 if not token: return
 try:
  async with httpx.AsyncClient(timeout=8) as client:
   response=await client.post(f"https://api.telegram.org/bot{token}/sendMessage",json={"chat_id":user_id,"text":message})
   if response.status_code>=400:
    print(f"Telegram notification rejected for user {user_id}: HTTP {response.status_code}")
 except Exception as exc:
  print(f"Telegram notification failed: {type(exc).__name__}")

async def create_deal_for_auction(session,auction):
 existing=(await session.execute(select(AuctionDeal).where(AuctionDeal.auction_id==auction.id))).scalar_one_or_none()
 if existing: return existing,False
 winner=(await session.execute(select(Bid).where(Bid.auction_id==auction.id).order_by(Bid.amount.desc(),Bid.created_at.asc()).limit(1))).scalar_one_or_none()
 if not winner: return None,False
 deal=AuctionDeal(auction_id=auction.id,buyer_id=winner.bidder_id,seller_id=auction.seller_id,amount=winner.amount,currency=auction.currency,status="winner_selected")
 session.add(deal)
 await session.flush()
 session.add(DealEvent(deal_id=deal.id,actor_id=None,event_type="deal_created",details="Winner selected; deal opened"))
 return deal,True

async def finalize_expired_auctions(session):
 expired=(await session.execute(select(Auction).where(Auction.status=="active",Auction.ends_at<=datetime.now(timezone.utc)).with_for_update())).scalars().all()
 notifications=[]
 for item in expired:
  item.status="ended"
  deal,created=await create_deal_for_auction(session,item)
  if created and deal:
   notifications.append((deal.buyer_id,f"You won the OneStop Auction lot: {item.title}. Open the Mini App to view next steps."))
   notifications.append((deal.seller_id,f"Your OneStop Auction has ended: {item.title}. A winner was selected; open your profile to review the deal."))
 if expired:
  await session.commit()
 for user_id,message in notifications:
  await notify_telegram(user_id,message)

async def expiry_worker():
 while True:
  try:
   async with Session() as session:
    await finalize_expired_auctions(session)
  except asyncio.CancelledError:
   raise
  except Exception as exc:
   print(f"Auction expiry worker error: {type(exc).__name__}")
  await asyncio.sleep(30)

def deal_out(deal,auction,uid):
 return {"id":deal.id,"auction":out(auction),"amount":str(deal.amount),"currency":deal.currency,"status":deal.status,"role":"buyer" if uid==deal.buyer_id else "seller","dispute_reason":deal.dispute_reason,"delivery_method":deal.delivery_method,"delivery_cost":deal.delivery_cost,"delivery_notes":deal.delivery_notes,"tracking_reference":deal.tracking_reference,"delivery_accepted_buyer":bool(deal.delivery_accepted_buyer),"delivery_accepted_seller":bool(deal.delivery_accepted_seller),"payment_status":deal.payment_status,"payment_tx_hash":deal.payment_tx_hash,"payment_network":deal.payment_network,"cancellation_requested_by_role":("buyer" if deal.cancellation_requested_by==deal.buyer_id else "seller") if deal.cancellation_requested_by else None,"cancellation_reason":deal.cancellation_reason,"shipped_at":deal.shipped_at.isoformat() if deal.shipped_at else None,"received_at":deal.received_at.isoformat() if deal.received_at else None,"created_at":deal.created_at.isoformat(),"updated_at":deal.updated_at.isoformat()}

def out(a, include_private=False):
 data={"id":a.id,"title":a.title,"description":a.description,"image_url":a.image_url,"category":a.category,"start_price":str(a.start_price),"current_price":str(a.current_price),"currency":a.currency,"ends_at":a.ends_at.isoformat(),"status":a.status,"country":a.country,"city":a.city,"placement_status":getattr(a,"placement_status","not_required"),"placement_fee_usdt":str(getattr(a,"placement_fee_usdt",Decimal("0")))}
 # Exact street address is private and is never included in public auction responses.
 if include_private: data["address"]=a.address
 return data
def telegram_reply_payload(message,webapp_url):
 chat_id=(message.get("chat") or {}).get("id")
 if not chat_id: return None
 text_value=(message.get("text") or "").strip()
 command=text_value.split(maxsplit=1)[0].split("@",1)[0].lower() if text_value.startswith("/") else ""
 open_button={"inline_keyboard":[[{"text":"Open OneStop Auction","web_app":{"url":webapp_url}}]]}
 if command=="/start":
  return {"chat_id":chat_id,"text":"Welcome to OneStop Auction. Discover items, place bids and manage your auctions in the Mini App.\n\nUse /auctions to open the marketplace or /help to see commands.","reply_markup":open_button}
 if command in ("/auctions","/app"):
  return {"chat_id":chat_id,"text":"Open the OneStop Auction marketplace:","reply_markup":open_button}
 if command=="/help":
  return {"chat_id":chat_id,"text":"OneStop Auction commands:\n/start — welcome and open the app\n/auctions — open the marketplace\n/help — show this help\n/myid — show your Telegram ID privately\n\nYou can also use the Open Auction button in the bot menu.","reply_markup":open_button}
 if command=="/myid":
  if (message.get("chat") or {}).get("type")!="private": return {"chat_id":chat_id,"text":"For privacy, send /myid to me in a private chat."}
  user_id=(message.get("from") or {}).get("id")
  return {"chat_id":chat_id,"text":f"Your Telegram ID: {user_id}. Send this number to the project owner for administrator setup."}
 return {"chat_id":chat_id,"text":"I received your message. To use OneStop Auction, send /start, /auctions, or /help, or open the app using the menu button."}

@app.post("/telegram/webhook")
async def telegram_webhook(request:Request, x_telegram_bot_api_secret_token:Optional[str]=Header(default=None)):
 secret=os.getenv("WEBHOOK_SECRET","")
 token=os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
 if not secret or not token: raise HTTPException(503,"Telegram webhook is not configured")
 if not x_telegram_bot_api_secret_token or not hmac.compare_digest(x_telegram_bot_api_secret_token,secret):
  raise HTTPException(403,"Invalid webhook secret")
 update=await request.json()
 message=update.get("message") or update.get("edited_message") or {}
 payload=telegram_reply_payload(message,os.getenv("WEBAPP_URL","https://onestop-auction-mini-app-production.up.railway.app"))
 if payload:
  async with httpx.AsyncClient(timeout=10) as client:
   response=await client.post(f"https://api.telegram.org/bot{token}/sendMessage",json=payload)
   if response.status_code>=400:
    print(f"Telegram sendMessage failed: HTTP {response.status_code}")
    raise HTTPException(502,"Telegram sendMessage failed")
 return {"ok":True}
@app.get("/telegram/info")
async def telegram_info():
 token=os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
 if not token: return {"configured":False}
 async with httpx.AsyncClient(timeout=10) as client:
  me_response=await client.get(f"https://api.telegram.org/bot{token}/getMe")
  webhook_response=await client.get(f"https://api.telegram.org/bot{token}/getWebhookInfo")
  me_response.raise_for_status(); webhook_response.raise_for_status()
  me_data=me_response.json().get("result",{})
  webhook=webhook_response.json().get("result",{})
  configured_url=os.getenv("WEBHOOK_URL","")
  return {"configured":True,"username":me_data.get("username"),"webhook_url":webhook.get("url"),"webhook_matches_configured_url":webhook.get("url")==configured_url,"pending_update_count":webhook.get("pending_update_count",0),"last_error_message":webhook.get("last_error_message")}
@app.get("/api/payments/config")
async def payment_config():
 # Live checkout remains hard-disabled until a reviewed escrow contract,
 # transaction construction, chain verification and release/refund paths exist.
 return {"enabled":False,"asset":"USDT","network":"TON","mode":"non_custodial_escrow","status":"integration_pending","reason":"escrow_contract_and_onchain_verifier_not_deployed","wallet_connection_available":True,"external_transfers_allowed":False}

@app.post("/api/admin/deals/{deal_id}/escrow/register",status_code=201)
async def register_deal_escrow(deal_id:int,payload:DealEscrowRegistration,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 expected_master=ton_raw_address(os.getenv("TON_ESCROW_TESTNET_USDT_MASTER_ADDRESS",""))
 if not expected_master: raise HTTPException(503,"TON testnet USDT master is not configured")
 raw_payload=payload.model_dump()
 for field in ("contract_address","jetton_master_address","jetton_wallet_address","buyer_address","seller_address"):
  normalized=ton_raw_address(raw_payload[field])
  if not normalized: raise HTTPException(422,f"Invalid TON address: {field}")
  raw_payload[field]=normalized
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if deal.status!="delivery_agreed" or not deal.delivery_accepted_buyer or not deal.delivery_accepted_seller:
   raise HTTPException(409,"Both participants must accept delivery terms before escrow registration")
  if deal.payment_status!="not_started":
   raise HTTPException(409,"Deal already has a payment lifecycle state")
  try:
   normalized=validate_escrow_registration(
    deal_currency=deal.currency,
    deal_amount=deal.amount,
    payload=raw_payload,
    expected_jetton_master=expected_master,
    now=int(datetime.now(timezone.utc).timestamp()),
   )
  except ValueError as exc:
   raise HTTPException(422,str(exc)) from exc
  for field,value in (
   ("deal_id",deal_id),
   ("contract_address",normalized["contract_address"]),
   ("jetton_wallet_address",normalized["jetton_wallet_address"]),
   ("funding_query_id",normalized["funding_query_id"]),
  ):
   existing=(await s.execute(select(DealEscrow).where(getattr(DealEscrow,field)==value))).scalar_one_or_none()
   if existing: raise HTTPException(409,f"Escrow {field} is already registered")
  row=DealEscrow(
   deal_id=deal_id,
   network="testnet",
   contract_address=normalized["contract_address"],
   jetton_master_address=normalized["jetton_master_address"],
   jetton_wallet_address=normalized["jetton_wallet_address"],
   buyer_address=normalized["buyer_address"],
   seller_address=normalized["seller_address"],
   amount_atomic=Decimal(normalized["amount_atomic"]),
   funding_query_id=normalized["funding_query_id"],
   funding_expires_at=datetime.fromtimestamp(normalized["funding_expires_at"],timezone.utc),
   contract_version=normalized["contract_version"],
   registration_status="unverified",
   created_by=uid,
  )
  s.add(row)
  s.add(DealEvent(deal_id=deal_id,actor_id=uid,event_type="escrow_registered",details="Testnet escrow metadata registered; on-chain verification and wallet ownership proof pending"))
  await s.commit(); await s.refresh(row)
  return {
   "ok":True,"deal_id":deal_id,"escrow_id":row.id,"network":row.network,
   "contract_address":row.contract_address,"jetton_wallet_address":row.jetton_wallet_address,
   "funding_expires_at":row.funding_expires_at.isoformat(),
   "registration_status":row.registration_status,"payment_enabled":False,
   "message":"Escrow metadata registered only. It is not verified and cannot accept production funds.",
  }

@app.get("/api/admin/deals/{deal_id}/escrow")
async def get_admin_deal_escrow(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 async with Session() as s:
  row=(await s.execute(select(DealEscrow).where(DealEscrow.deal_id==deal_id))).scalar_one_or_none()
  if not row: raise HTTPException(404,"Escrow is not registered for this deal")
  return {
   "deal_id":row.deal_id,"network":row.network,"contract_address":row.contract_address,
   "jetton_master_address":row.jetton_master_address,"jetton_wallet_address":row.jetton_wallet_address,
   "buyer_address":row.buyer_address,"seller_address":row.seller_address,
   "amount_atomic":int(row.amount_atomic),"funding_query_id":row.funding_query_id,
   "funding_expires_at":row.funding_expires_at.isoformat(),"contract_version":row.contract_version,
   "registration_status":row.registration_status,
   "last_verified_at":row.last_verified_at.isoformat() if row.last_verified_at else None,
   "last_trace_id":row.last_trace_id,"last_transaction_hash":row.last_transaction_hash,"last_error":row.last_error,
  }

@app.post("/api/admin/deals/{deal_id}/escrow/recovery/verify")
async def verify_deal_escrow_recovery(
 deal_id:int,
 payload:RecoveryVerificationRequest,
 x_telegram_init_data:Optional[str]=Header(default=None),
):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 if not re.fullmatch(r"[0-9a-fA-F]{64}",payload.trace_id):
  raise HTTPException(422,"Trace ID must be a 32-byte hexadecimal TON trace ID")
 now_epoch=int(datetime.now(timezone.utc).timestamp())
 if payload.expires_at<=now_epoch or payload.expires_at>now_epoch+900:
  raise HTTPException(422,"Recovery confirmation expiry must be within the next 15 minutes")

 async with Session() as s:
  row=(await s.execute(select(DealEscrow).where(DealEscrow.deal_id==deal_id))).scalar_one_or_none()
  if not row: raise HTTPException(404,"Escrow is not registered for this deal")
  if row.network!="testnet":
   raise HTTPException(409,"Recovery verification is restricted to TON testnet")
  configured_master=ton_raw_address(os.getenv("TON_ESCROW_TESTNET_USDT_MASTER_ADDRESS",""))
  registered_master=ton_raw_address(row.jetton_master_address)
  escrow_wallet=ton_raw_address(row.jetton_wallet_address)
  escrow_owner=ton_raw_address(row.contract_address)
  buyer_owner=ton_raw_address(row.buyer_address)
  if not configured_master or registered_master!=configured_master:
   raise HTTPException(409,"Registered Jetton master does not match the configured testnet USDT master")
  if not escrow_wallet or not escrow_owner or not buyer_owner:
   raise HTTPException(409,"Registered escrow wallet, escrow contract, or buyer address is invalid")

  trace_id=payload.trace_id.lower()
  try:
   escrow_wallet_result=await tonapi_get_method(row.jetton_master_address,"get_wallet_address",[escrow_owner])
   escrow_wallet_decoded=escrow_wallet_result.get("decoded") or {}
   escrow_wallet_value=None
   if isinstance(escrow_wallet_decoded,dict):
    escrow_wallet_value=escrow_wallet_decoded.get("jetton_wallet_address") or escrow_wallet_decoded.get("wallet_address")
   derived_escrow_wallet=ton_raw_address(escrow_wallet_value) or ton_raw_address(tonapi_stack_address(escrow_wallet_result,0))
   if derived_escrow_wallet!=escrow_wallet:
    raise HTTPException(409,"Registered escrow Jetton wallet is not derived from this escrow contract and master")
   wallet_result=await tonapi_get_method(row.jetton_master_address,"get_wallet_address",[buyer_owner])
   decoded=wallet_result.get("decoded") or {}
   buyer_wallet_value=None
   if isinstance(decoded,dict):
    buyer_wallet_value=decoded.get("jetton_wallet_address") or decoded.get("wallet_address")
   buyer_wallet=ton_raw_address(buyer_wallet_value) or ton_raw_address(tonapi_stack_address(wallet_result,0))
   if not buyer_wallet:
    raise ValueError("Jetton master did not return the buyer's wallet address")

   trace=await tonapi_get("https://tonapi.io/v2/traces/"+quote(trace_id,safe=""))
   history_url="https://tonapi.io/v2/accounts/"+quote(row.jetton_wallet_address,safe="")+"/jettons/history"
   operations=[]
   before_lt=None
   history_complete=False
   found_candidate=False
   for _page in range(20):
    params={"limit":1000}
    if before_lt is not None:
     params["before_lt"]=before_lt
    history=await tonapi_get(history_url,params)
    page=history.get("operations",[]) if isinstance(history,dict) else []
    if not isinstance(page,list):
     raise ValueError("Unexpected TONAPI Jetton history response")
    operations.extend(item for item in page if isinstance(item,dict))
    for item in page:
     item_trace=str(item.get("trace_id") or "").lower().removeprefix("0x")
     raw_query_id=item.get("query_id")
     if isinstance(raw_query_id,bool):
      continue
     try:
      item_query_id=int(raw_query_id)
     except (TypeError,ValueError,OverflowError):
      continue
     if item_trace==trace_id and item_query_id==payload.operation_id:
      found_candidate=True
      break
    if found_candidate:
     break
    next_from=history.get("next_from") if isinstance(history,dict) else None
    if not next_from:
     history_complete=True
     break
    try:
     next_cursor=int(next_from)
    except (TypeError,ValueError,OverflowError):
     raise ValueError("Invalid TONAPI Jetton history cursor")
    if before_lt is not None and next_cursor>=before_lt:
     raise ValueError("TONAPI Jetton history cursor did not move backwards")
    before_lt=next_cursor
  except HTTPException:
   raise
  except Exception as exc:
   print(f"TONAPI recovery verification unavailable: {type(exc).__name__}")
   raise HTTPException(503,"Blockchain recovery verification is temporarily unavailable. No confirmation was produced.") from exc

  match=verify_recovery_recipient_transfer(
   trace,
   operations,
   expected_trace_id=trace_id,
   jetton_master=row.jetton_master_address,
   escrow_jetton_wallet=escrow_wallet,
   escrow_owner=escrow_owner,
   buyer_jetton_wallet=buyer_wallet,
   buyer_owner=buyer_owner,
   amount=payload.amount_atomic,
   operation_id=payload.operation_id,
  )
  if match is None:
   return JSONResponse(status_code=202,content={
    "verified":False,
    "status":"pending" if not history_complete else "not_verified",
    "deal_id":deal_id,
    "operation_id":payload.operation_id,
    "trace_id":trace_id,
    "message":"No exact finalized escrow-to-buyer Jetton transfer was proven. Do not submit ConfirmRecovery.",
   })

  transaction_hash=match.get("tx_id") or match.get("transaction_hash")
  s.add(DealEvent(
   deal_id=deal_id,
   actor_id=uid,
   event_type="escrow_recovery_recipient_verified",
   details=f"Testnet recovery operation {payload.operation_id} recipient transfer verified",
  ))
  await s.commit()
  return {
   "verified":True,
   "status":"recipient_transfer_finalized",
   "network":"testnet",
   "deal_id":deal_id,
   "trace_id":trace_id,
   "transaction_hash":transaction_hash,
   "amount_atomic":payload.amount_atomic,
   "operation_id":payload.operation_id,
   "buyer_jetton_wallet":buyer_wallet,
   "confirm_recovery":{
    "operation_id":payload.operation_id,
    "nonce":payload.nonce,
    "expires_at":payload.expires_at,
   },
   "submission":"unsigned payload only; configured resolver multisig must submit ConfirmRecovery",
   "payment_enabled":False,
  }

@app.get("/api/deals/{deal_id}/payment")
async def deal_payment_status(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=await s.get(AuctionDeal,deal_id)
  if not deal: raise HTTPException(404,"Deal not found")
  deal_participant(deal,uid)
  return {"deal_id":deal.id,"payment_status":deal.payment_status,"enabled":False,"asset":"USDT","network":"TON","mode":"non_custodial_escrow","message":"Secure escrow checkout is not live. Do not transfer cryptocurrency outside OneStop."}

@app.get("/health")
async def health():
 try:
  async with Session() as s: await s.execute(select(1))
 except Exception as exc:
  print(f"Database health check failed: {type(exc).__name__}")
  return JSONResponse(status_code=503,content={"ok":False,"service":"onestop-auction-api","database":False})
 return {"ok":True,"service":"onestop-auction-api","database":True,"telegram_configured":bool(os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")),"webhook_configured":bool(os.getenv("WEBHOOK_SECRET") and os.getenv("WEBHOOK_URL"))}
# Public indicative FX quotes. Auction balances remain denominated in crypto;
# fiat is a display/input denomination converted using this server quote.
_rate_cache = {}
_rate_cache_lock = asyncio.Lock()
@app.get("/api/rates")
async def rates(fiat: str = "USD"):
 fiat=fiat.upper()
 supported={"USD","EUR","GBP","CAD","AUD","CHF","JPY","THB"}
 if fiat not in supported: raise HTTPException(400,"Unsupported fiat currency")
 cached=_rate_cache.get(fiat)
 if cached and time.time()-cached["at"]<300:
  return cached["data"]
 # Coalesce simultaneous cold/expired-cache requests so a burst of Mini App
 # clients does not fan out into duplicate requests to public FX providers.
 async with _rate_cache_lock:
  cached=_rate_cache.get(fiat)
  if cached and time.time()-cached["at"]<300:
   return cached["data"]
  try:
   async with httpx.AsyncClient(timeout=12) as client:
    crypto_response=await client.get("https://api.coingecko.com/api/v3/simple/price",params={"ids":"tether,the-open-network,bitcoin,ethereum","vs_currencies":"usd"})
    crypto_response.raise_for_status(); crypto=crypto_response.json()
    fiat_per_usd=1.0
    if fiat!="USD":
     fx_response=await client.get("https://api.frankfurter.dev/v1/latest",params={"from":"USD","to":fiat})
     fx_response.raise_for_status(); fiat_per_usd=float(fx_response.json()["rates"][fiat])
   ids={"USDT":"tether","TON":"the-open-network","BTC":"bitcoin","ETH":"ethereum"}
   fiat_per_crypto={symbol:float(crypto[coin]["usd"])*fiat_per_usd for symbol,coin in ids.items()}
   result={"fiat":fiat,"fiat_per_crypto":fiat_per_crypto,"crypto_per_fiat":{k:1/v for k,v in fiat_per_crypto.items()},"updated_at":datetime.now(timezone.utc).isoformat(),"indicative":True,"stale":False,"sources":["CoinGecko","Frankfurter"]}
   _rate_cache[fiat]={"at":time.time(),"data":result}
   return result
  except Exception as exc:
   print(f"FX quote unavailable: {type(exc).__name__}")
   # Serve the last verified quote during provider outages, even when stale.
   # Preserve its original timestamp and expose stale=true to the client.
   if cached:
    fallback=dict(cached["data"])
    fallback["stale"]=True
    return fallback
   raise HTTPException(503,"Live exchange rates are temporarily unavailable")
@app.post("/api/uploads",status_code=201)
async def upload_product_image(file:UploadFile=File(...),x_telegram_init_data:Optional[str]=Header(default=None)):
 telegram_user(x_telegram_init_data)
 if file.content_type not in {"image/jpeg","image/png","image/webp","image/heic","image/heif"}:
  raise HTTPException(415,"Upload a JPG, PNG, WEBP or HEIC image")
 raw=await file.read(8*1024*1024+1)
 if len(raw)>8*1024*1024:
  raise HTTPException(413,"Image must be 8 MB or smaller")
 try:
  image=Image.open(io.BytesIO(raw))
  image=ImageOps.exif_transpose(image)
  if image_contains_off_platform_contact(image):
   raise HTTPException(422,"Photos containing phone numbers, usernames, email addresses or contact details cannot be uploaded")
  image.thumbnail((2000,2000),Image.Resampling.LANCZOS)
  if image.mode not in ("RGB","RGBA"):
   image=image.convert("RGBA" if "transparency" in image.info else "RGB")
  output=io.BytesIO()
  image.save(output,format="WEBP",quality=82,method=6)
  optimized=output.getvalue()
 except HTTPException:
  raise
 except Exception:
  raise HTTPException(400,"The selected file is not a valid image")
 async with Session() as session:
  asset=ProductImage(content_type="image/webp",data=optimized)
  session.add(asset); await session.commit(); await session.refresh(asset)
  return {"id":asset.id,"url":f"/api/uploads/{asset.id}","content_type":asset.content_type,"size":len(optimized)}
@app.get("/api/uploads/{image_id}")
async def get_product_image(image_id:int):
 async with Session() as session:
  asset=await session.get(ProductImage,image_id)
  if not asset: raise HTTPException(404,"Image not found")
  return StreamingResponse(io.BytesIO(asset.data),media_type=asset.content_type,headers={"Cache-Control":"public, max-age=31536000, immutable"})
@app.get("/api/auctions")
async def auctions(category:Optional[str]=None,q:Optional[str]=None,country:Optional[str]=None,city:Optional[str]=None):
 async with Session() as s:
  # Expire lots and create winner records exactly once.
  await finalize_expired_auctions(s)
  stmt=select(Auction).where(Auction.status=="active").order_by(Auction.ends_at.asc())
  if category and category!="All": stmt=stmt.where(Auction.category==category)
  if q: stmt=stmt.where(Auction.title.ilike(f"%{q}%"))
  if country: stmt=stmt.where(Auction.country.ilike(country))
  if city: stmt=stmt.where(Auction.city.ilike(f"%{city}%"))
  return [out(a) for a in (await s.execute(stmt)).scalars().all()]
@app.get("/api/auctions/{aid}")
async def auction(aid:int):
 async with Session() as s:
  await finalize_expired_auctions(s)
  a=await s.get(Auction,aid)
  if not a: raise HTTPException(404,"Auction not found")
  bids=(await s.execute(select(Bid).where(Bid.auction_id==aid).order_by(Bid.amount.desc()))).scalars().all()
  data=out(a); data["bids"]=[{"amount":str(b.amount),"created_at":b.created_at.isoformat()} for b in bids]
  return data
PREMIUM_CATEGORIES={'business','real_estate','land','company_shares'}
PREMIUM_PLACEMENT_FEE_USDT=Decimal('25')
TON_USDT_MASTER_ADDRESS="EQCxE6mUtQJKFnGfaROTKOt1lZbDiiX1kCixRv7Nw2Id_sDs"

def ton_raw_address(value):
 if isinstance(value,dict):
  for key in ("raw_form","address","bounceable","non_bounceable","b64url","b64"):
   if key in value:
    result=ton_raw_address(value[key])
    if result: return result
  return None
 if not isinstance(value,str): return None
 value=value.strip()
 if re.fullmatch(r"-?\d:[0-9a-fA-F]{64}",value):
  workchain,account=value.split(":",1)
  return f"{int(workchain)}:{account.lower()}"
 try:
  padded=value.replace("-","+").replace("_","/")
  padded += "="*((4-len(padded)%4)%4)
  raw=base64.b64decode(padded,validate=True)
  if len(raw)!=36 or binascii.crc_hqx(raw[:34],0)!=int.from_bytes(raw[34:36],"big"): return None
  workchain=struct.unpack("b",raw[1:2])[0]
  return f"{workchain}:{raw[2:34].hex()}"
 except Exception:
  return None

def tonapi_stack_address(result,index=0):
 stack=result.get("stack",[]) if isinstance(result,dict) else []
 if not isinstance(stack,list) or len(stack)<=index: return None
 def find(node):
  if isinstance(node,str): return node if ton_raw_address(node) else None
  if isinstance(node,dict):
   for key in ("value","address","jetton_wallet_address","wallet_address","slice"):
    if key in node:
     found=find(node[key])
     if found: return found
   return None
  if isinstance(node,list):
   for child in node:
    found=find(child)
    if found: return found
  return None
 return find(stack[index])

TONAPI_REQUEST_LOCK=asyncio.Lock()
TONAPI_LAST_REQUEST=0.0

async def tonapi_get(url,params=None):
 global TONAPI_LAST_REQUEST
 async with TONAPI_REQUEST_LOCK:
  minimum_interval=0.15 if os.getenv("TONAPI_TOKEN","").strip() else 4.1
  wait=minimum_interval-(time.monotonic()-TONAPI_LAST_REQUEST)
  if wait>0: await asyncio.sleep(wait)
  async with httpx.AsyncClient(timeout=15) as client:
   response=await client.get(url,params=params,headers=tonapi_headers())
   TONAPI_LAST_REQUEST=time.monotonic()
   if response.status_code==429:
    retry_after=response.headers.get("Retry-After","4")
    try: delay=min(max(float(retry_after),1.0),10.0)
    except Exception: delay=4.1
    await asyncio.sleep(delay)
    response=await client.get(url,params=params,headers=tonapi_headers())
    TONAPI_LAST_REQUEST=time.monotonic()
   response.raise_for_status()
   return response.json()

async def tonapi_get_method(account,method,args=None):
 url="https://tonapi.io/v2/blockchain/accounts/"+quote(account,safe="")+"/methods/"+quote(method,safe="")
 params={"args":args} if args else None
 return await tonapi_get(url,params)

def tonapi_headers():
 token=os.getenv("TONAPI_TOKEN","").strip()
 return {"Authorization":f"Bearer {token}"} if token else {}

def tonapi_text(value):
 if isinstance(value,str): return value.strip()
 if isinstance(value,dict):
  for key in ("comment","text","value","payload"):
   found=tonapi_text(value.get(key))
   if found: return found
 return ""

def placement_transfer_matches_invoice(operation,invoice,treasury_raw,master_raw):
 # TONAPI's JettonOperation schema does not include a mandatory "success" field.
 # The history endpoint returns indexed transfer operations; reject an explicit
 # failure/scam flag if present, but do not reject valid records just because the
 # optional field is absent.
 if not isinstance(operation,dict) or operation.get("operation")!="transfer": return False
 if operation.get("success") is False or operation.get("is_scam") is True: return False
 jetton=operation.get("jetton") or {}
 jetton_address=jetton.get("address") if isinstance(jetton,dict) else jetton
 destination=operation.get("destination")
 amount=str(operation.get("amount",""))
 tx_hash=str(operation.get("transaction_hash") or "")
 payload_text=tonapi_text(operation.get("payload")) or tonapi_text(operation.get("comment"))
 try: transfer_time=datetime.fromtimestamp(int(operation.get("utime")),timezone.utc)
 except (TypeError,ValueError,OverflowError): return False
 created_at=invoice.created_at
 expires_at=invoice.expires_at
 if created_at.tzinfo is None: created_at=created_at.replace(tzinfo=timezone.utc)
 if expires_at.tzinfo is None: expires_at=expires_at.replace(tzinfo=timezone.utc)
 expected_payers={x for x in (ton_raw_address(invoice.payer_address),ton_raw_address(invoice.payer_jetton_wallet)) if x}
 return bool(
  ton_raw_address(jetton_address)==master_raw
  and ton_raw_address(destination)==treasury_raw
  and amount=="25000000"
  and payload_text==invoice.memo
  and tx_hash
  and ton_raw_address(operation.get("source")) in expected_payers
  and created_at-timedelta(seconds=5)<=transfer_time<=expires_at
 )

@app.get('/api/placements/config')
async def placement_config():
 treasury=os.getenv("TON_TREASURY_ADDRESS","").strip()
 configured=bool(ton_raw_address(treasury))
 return {'enabled':configured,'mode':'direct_merchant_payment','fee':str(PREMIUM_PLACEMENT_FEE_USDT),'currency':'USDT','network':'TON','jetton_master':TON_USDT_MASTER_ADDRESS,'treasury_address':treasury if configured else None,'duration':'same_as_auction','categories':sorted(PREMIUM_CATEGORIES),'transaction_commission':False,'status':'ready' if configured else 'merchant_wallet_required','verification':'TONAPI Jetton transfer history','api_key_configured':bool(os.getenv("TONAPI_TOKEN"))}

@app.post("/api/auctions/{aid}/placement/invoice")
async def create_placement_invoice(aid:int,payer_address:str,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 treasury=os.getenv("TON_TREASURY_ADDRESS","").strip()
 if not ton_raw_address(treasury):
  raise HTTPException(503,"Premium checkout is not configured yet. Merchant wallet setup is required.")
 payer_raw=ton_raw_address(payer_address)
 if not payer_raw:
  raise HTTPException(422,"A valid connected TON wallet address is required")
 try:
  wallet_result=await tonapi_get_method(TON_USDT_MASTER_ADDRESS,"get_wallet_address",[payer_raw])
  decoded=wallet_result.get("decoded") or {}
  sender_jetton_wallet=(decoded.get("jetton_wallet_address") or decoded.get("wallet_address")) if isinstance(decoded,dict) else None
  sender_jetton_wallet=sender_jetton_wallet or tonapi_stack_address(wallet_result,0)
  if not sender_jetton_wallet or not ton_raw_address(sender_jetton_wallet):
   raise ValueError("Jetton master did not return a valid sender wallet")
  wallet_data=await tonapi_get_method(sender_jetton_wallet,"get_wallet_data")
  wallet_decoded=wallet_data.get("decoded") or {}
  wallet_stack_owner=tonapi_stack_address(wallet_data,1)
  wallet_stack_master=tonapi_stack_address(wallet_data,2)
  owner_value=(wallet_decoded.get("owner_address") or wallet_decoded.get("owner")) if isinstance(wallet_decoded,dict) else None
  master_value=(wallet_decoded.get("jetton_master") or wallet_decoded.get("jetton") or wallet_decoded.get("jetton_master_address")) if isinstance(wallet_decoded,dict) else None
  owner_raw=ton_raw_address(owner_value) or ton_raw_address(wallet_stack_owner)
  sender_master_raw=ton_raw_address(master_value) or ton_raw_address(wallet_stack_master)
  if owner_raw!=payer_raw or sender_master_raw!=ton_raw_address(TON_USDT_MASTER_ADDRESS):
   raise ValueError("Resolved sender jetton wallet does not match the connected owner and USDT master")
 except Exception as exc:
  print(f"TONAPI sender jetton wallet resolution failed: {type(exc).__name__}")
  raise HTTPException(503,"Could not verify the connected wallet's USDT jetton wallet. Please retry.")
 async with Session() as s:
  auction=(await s.execute(select(Auction).where(Auction.id==aid).with_for_update())).scalar_one_or_none()
  if not auction: raise HTTPException(404,"Auction not found")
  if auction.seller_id!=uid: raise HTTPException(403,"Only the listing owner can pay for placement")
  if auction.category not in PREMIUM_CATEGORIES: raise HTTPException(400,"This category does not require paid placement")
  if auction.placement_status=="paid" and auction.status=="active":
   return {"status":"paid","auction_id":aid}
  if auction.status!="pending_payment" or auction.placement_status!="pending_payment":
   raise HTTPException(409,"This listing is not awaiting placement payment")
  now=datetime.now(timezone.utc)
  invoice=(await s.execute(select(PlacementPayment).where(PlacementPayment.auction_id==aid,PlacementPayment.seller_id==uid,PlacementPayment.status=="pending",PlacementPayment.expires_at>now).order_by(PlacementPayment.id.desc()).limit(1))).scalar_one_or_none()
  if not invoice:
   invoice=PlacementPayment(auction_id=aid,seller_id=uid,memo="ONESTOP-PLACE-"+str(aid)+"-"+secrets.token_hex(12).upper(),fee_usdt=PREMIUM_PLACEMENT_FEE_USDT,status="pending",payer_address=payer_raw,payer_jetton_wallet=ton_raw_address(sender_jetton_wallet),created_at=now,expires_at=now+timedelta(minutes=30))
   s.add(invoice)
  else:
   invoice.payer_address=payer_raw
   invoice.payer_jetton_wallet=ton_raw_address(sender_jetton_wallet)
  await s.commit(); await s.refresh(invoice)
  return {"status":"pending","auction_id":aid,"invoice_id":invoice.id,"memo":invoice.memo,"fee":"25","currency":"USDT","amount_atomic":"25000000","jetton_decimals":6,"network":"TON","network_id":"-239","master_address":TON_USDT_MASTER_ADDRESS,"destination":treasury,"sender_jetton_wallet":sender_jetton_wallet,"expires_at":invoice.expires_at.isoformat(),"verification":"server-side TONAPI Jetton history"}

@app.post("/api/auctions/{aid}/placement/verify")
async def verify_placement_payment(aid:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 treasury=os.getenv("TON_TREASURY_ADDRESS","").strip()
 treasury_raw=ton_raw_address(treasury)
 if not treasury_raw: raise HTTPException(503,"Premium checkout is not configured")
 master_raw=ton_raw_address(TON_USDT_MASTER_ADDRESS)
 async with Session() as s:
  auction=(await s.execute(select(Auction).where(Auction.id==aid).with_for_update())).scalar_one_or_none()
  if not auction: raise HTTPException(404,"Auction not found")
  if auction.seller_id!=uid: raise HTTPException(403,"Only the listing owner can verify placement payment")
  if auction.placement_status=="paid" and auction.status=="active":
   return {"status":"paid","auction_id":aid,"message":"Placement already paid"}
  invoice=(await s.execute(select(PlacementPayment).where(PlacementPayment.auction_id==aid,PlacementPayment.seller_id==uid,PlacementPayment.status=="pending").order_by(PlacementPayment.id.desc()).limit(1).with_for_update())).scalar_one_or_none()
  if not invoice: raise HTTPException(404,"No pending placement invoice")
  now=datetime.now(timezone.utc)
  if invoice.expires_at<now: raise HTTPException(410,"Placement invoice expired. Create a new invoice.")
  url="https://tonapi.io/v2/accounts/"+quote(treasury,safe="")+"/jettons/history"
  # TONAPI returns newest-first and uses before_lt/next_from for pagination.
  # Scan back to this invoice's creation time instead of silently limiting
  # verification to the latest 100 treasury transfers.
  operations=[]
  invoice_created_at=invoice.created_at
  if invoice_created_at.tzinfo is None: invoice_created_at=invoice_created_at.replace(tzinfo=timezone.utc)
  invoice_created_epoch=int(invoice_created_at.timestamp())
  before_lt=None
  history_scan_complete=False
  try:
   for _page in range(20):
    params={"limit":1000}
    if before_lt is not None: params["before_lt"]=before_lt
    history=await tonapi_get(url,params)
    page=history.get("operations",[]) if isinstance(history,dict) else []
    if not isinstance(page,list): raise ValueError("Unexpected TONAPI jetton history shape")
    operations.extend(item for item in page if isinstance(item,dict))
    # A page older than this invoice proves all still-older transfers are irrelevant.
    if page:
     oldest=[]
     for item in page:
      try: oldest.append(int(item.get("utime",0)))
      except (TypeError,ValueError): pass
     if oldest and min(oldest)<invoice_created_epoch-5:
      history_scan_complete=True
      break
    next_from=history.get("next_from") if isinstance(history,dict) else None
    if not next_from:
     history_scan_complete=True
     break
    try: next_cursor=int(next_from)
    except (TypeError,ValueError): raise ValueError("Invalid TONAPI history cursor")
    if before_lt is not None and next_cursor>=before_lt:
     raise ValueError("TONAPI history cursor did not move backwards")
    before_lt=next_cursor
   else:
    # Fail closed if a very busy treasury exceeds the bounded scan window.
    history_scan_complete=False
  except Exception as exc:
   print(f"TONAPI placement verification unavailable: {type(exc).__name__}")
   raise HTTPException(503,"Blockchain verification is temporarily unavailable. Please retry.")
  if not history_scan_complete:
   return {"status":"pending","auction_id":aid,"message":"Payment history is unusually busy; verification will retry. No listing was published."}
  match=None
  for operation in operations:
   if placement_transfer_matches_invoice(operation,invoice,treasury_raw,master_raw):
    match=operation
    break
  if not match:
   return {"status":"pending","auction_id":aid,"message":"No finalized matching USDT transfer found yet. No listing was published."}
  tx_hash=str(match["transaction_hash"])
  duplicate=(await s.execute(select(PlacementPayment).where(PlacementPayment.tx_hash==tx_hash))).scalar_one_or_none()
  if duplicate and duplicate.id!=invoice.id:
   raise HTTPException(409,"This blockchain transaction has already been used")
  invoice.status="paid"; invoice.tx_hash=tx_hash
  source=match.get("source")
  invoice.payer_address=str(source.get("address") or source.get("raw_form") or "") if isinstance(source,dict) else str(source or "")
  invoice.paid_at=datetime.now(timezone.utc)
  auction.placement_status="paid"
  auction.status="active"
  s.add(FinanceLedger(source_key=f"placement:{invoice.id}",entry_type="placement_revenue",amount=invoice.fee_usdt,currency="USDT",status="settled",reference_id=invoice.id))
  original_duration=auction.ends_at-auction.created_at
  if original_duration.total_seconds()>0:
   auction.ends_at=now+original_duration
  await s.commit()
  return {"status":"paid","auction_id":aid,"transaction_hash":tx_hash,"message":"USDT payment verified on TON. Listing is now published."}
@app.post("/api/auctions",status_code=201)
async def create(payload:AuctionCreate,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 # Enforce the no-direct-contact rule across every user-controlled text field,
 # not only the title and description. Keep the check server-side so clients cannot bypass it.
 user_text_fields={
  "title":payload.title,
  "description":payload.description,
  "country":payload.country,
  "city":payload.city,
  "address":payload.address or "",
  "image_url":payload.image_url or "",
 }
 blocked_fields=[name for name,value in user_text_fields.items() if contains_off_platform_contact(value)]
 if blocked_fields:
  raise HTTPException(422,"Personal contacts, usernames, phone numbers, email addresses and external links are not allowed anywhere in an auction listing")
 async with Session() as s:
  premium=payload.category in PREMIUM_CATEGORIES
  a=Auction(title=payload.title,description=payload.description,image_url=payload.image_url,category=payload.category,seller_id=uid,start_price=payload.start_price,current_price=payload.start_price,currency=payload.currency.upper(),country=payload.country.strip(),city=payload.city.strip(),address=(payload.address or "").strip() or None,ends_at=datetime.now(timezone.utc)+timedelta(hours=payload.duration_hours),status='pending_payment' if premium else 'active')
  a.placement_status='pending_payment' if premium else 'not_required'
  a.placement_fee_usdt=PREMIUM_PLACEMENT_FEE_USDT if premium else Decimal('0')
  s.add(a); await s.commit(); await s.refresh(a); return out(a,include_private=True)
@app.post("/api/auctions/{aid}/close")
async def close_auction(aid:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  a=(await s.execute(select(Auction).where(Auction.id==aid).with_for_update())).scalar_one_or_none()
  if not a: raise HTTPException(404,"Auction not found")
  if a.seller_id!=uid: raise HTTPException(403,"Only the seller can close this auction")
  if a.status!="active": raise HTTPException(409,"Auction is not active")
  a.status="closed"
  deal,created=await create_deal_for_auction(s,a)
  await s.commit()
  if created and deal:
   await notify_telegram(deal.buyer_id,f"You won the OneStop Auction lot: {a.title}. Open the Mini App to view next steps.")
   await notify_telegram(deal.seller_id,f"Your OneStop Auction has ended: {a.title}. A winner was selected; open your profile to review the deal.")
  return {"ok":True,"auction":out(a,include_private=True),"winner_selected":bool(deal)}
@app.post("/api/auctions/{aid}/bids",status_code=201)
async def bid(aid:int,payload:BidCreate,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  a=(await s.execute(select(Auction).where(Auction.id==aid).with_for_update())).scalar_one_or_none()
  if not a or a.status!="active": raise HTTPException(404,"Active auction not found")
  now=datetime.now(timezone.utc)
  if a.ends_at.tzinfo is None: a.ends_at=a.ends_at.replace(tzinfo=timezone.utc)
  if a.ends_at<=now: raise HTTPException(409,"Auction ended")
  if uid==a.seller_id: raise HTTPException(403,"Seller cannot bid on own auction")
  recent_bid_count=(await s.execute(select(func.count(Bid.id)).where(Bid.bidder_id==uid,Bid.created_at>=now-timedelta(seconds=60)))).scalar_one()
  if recent_bid_count>=20: raise HTTPException(429,"You have placed too many bids in a short time. Please wait a minute and try again.")
  if payload.amount<=a.current_price: raise HTTPException(400,"Bid must exceed current price")
  previous=(await s.execute(select(Bid).where(Bid.auction_id==aid).order_by(Bid.amount.desc(),Bid.created_at.asc()).limit(1))).scalar_one_or_none()
  a.ends_at,a.sniping_extensions,anti_sniping_extended=extend_auction_if_needed(a.ends_at,now,a.sniping_extensions or 0)
  a.current_price=payload.amount; s.add(Bid(auction_id=aid,bidder_id=uid,amount=payload.amount)); await s.commit()
  if previous and previous.bidder_id!=uid:
   await notify_telegram(previous.bidder_id,f"You have been outbid on OneStop Auction: {a.title}. Place a higher bid if the auction is still active.")
  token=os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
  if token:
   try:
    async with httpx.AsyncClient(timeout=8) as client:
     await client.post(f"https://api.telegram.org/bot{token}/sendMessage",json={"chat_id":a.seller_id,"text":f"New bid on {a.title}: {payload.amount} {a.currency}"})
   except Exception as exc: print(f"Bid notification failed: {type(exc).__name__}")
  return {"ok":True,"current_price":str(a.current_price),"ends_at":a.ends_at.isoformat(),"anti_sniping_extended":anti_sniping_extended}
@app.get("/api/me")
async def me(x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  own=(await s.execute(select(Auction).where(Auction.seller_id==uid).order_by(Auction.created_at.desc()))).scalars().all()
  bid_rows=(await s.execute(select(Bid,Auction).join(Auction,Auction.id==Bid.auction_id).where(Bid.bidder_id==uid).order_by(Bid.created_at.desc()))).all()
  deal_rows=(await s.execute(select(AuctionDeal,Auction).join(Auction,Auction.id==AuctionDeal.auction_id).where((AuctionDeal.buyer_id==uid)|(AuctionDeal.seller_id==uid)).order_by(AuctionDeal.updated_at.desc()))).all()
  review_rows=(await s.execute(select(DealReview.deal_id).where(DealReview.reviewer_id==uid))).scalars().all()
  return {"wallet":None,"my_auctions":[out(a,include_private=True) for a in own],"my_bids":[{"auction":out(a),"amount":str(b.amount),"created_at":b.created_at.isoformat()} for b,a in bid_rows],"my_deals":[{**deal_out(d,a,uid),"review_submitted":d.id in review_rows} for d,a in deal_rows]}

@app.post("/api/deals/{deal_id}/confirm")
async def confirm_deal(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if uid!=deal.seller_id: raise HTTPException(403,"Only the seller can confirm item availability")
  if deal.status!="winner_selected": raise HTTPException(409,"Deal cannot be confirmed in its current state")
  deal.status="seller_confirmed"
  deal.updated_at=datetime.now(timezone.utc)
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="seller_confirmed",details="Seller confirmed item availability"))
  await s.commit()
  await notify_telegram(deal.buyer_id,"The seller confirmed that the OneStop Auction item is available. Secure crypto checkout is not yet integrated; do not transfer funds outside the platform.")
  return {"ok":True,"status":deal.status,"payment_enabled":False,"message":"Seller confirmed availability. Secure crypto checkout is not yet integrated; do not transfer funds outside the platform."}

class DealDispute(BaseModel):
 reason:str=Field(min_length=5,max_length=500)
class DealReviewCreate(BaseModel):
 rating:int=Field(ge=1,le=5)
 comment:str=Field(default="",max_length=500)
class DealMessageCreate(BaseModel):
 body:str=Field(min_length=1,max_length=1000)
class DeliveryTerms(BaseModel):
 method:str=Field(min_length=2,max_length=80)
 cost:str=Field(default="0",max_length=40)
 notes:str=Field(default="",max_length=500)
class TrackingUpdate(BaseModel):
 reference:str=Field(min_length=2,max_length=120)
class CancellationRequest(BaseModel):
 reason:str=Field(min_length=5,max_length=500)


class EvidenceNote(BaseModel):
 note:str=Field(default="",max_length=500)
class AuctionReportCreate(BaseModel):
 reason:str=Field(min_length=5,max_length=500)
class AdminDisputeResolution(BaseModel):
 decision:Literal["received","cancelled"]
 note:str=Field(min_length=3,max_length=500)
class AdminReportResolution(BaseModel):
 decision:Literal["block","dismiss"]
 note:str=Field(min_length=3,max_length=500)
def require_admin(uid:int):
 allowed={int(x.strip()) for x in os.getenv("ADMIN_TELEGRAM_IDS","").split(",") if x.strip().isdigit()}
 if not allowed or uid not in allowed: raise HTTPException(403,"Administrator access required")

@app.get("/api/auctions/{auction_id}/seller-reputation")
async def auction_seller_reputation(auction_id:int):
 async with Session() as s:
  auction=await s.get(Auction,auction_id)
  if not auction: raise HTTPException(404,"Auction not found")
  rows=(await s.execute(select(DealReview.rating).where(DealReview.reviewee_id==auction.seller_id))).scalars().all()
  completed=(await s.execute(select(func.count(AuctionDeal.id)).where(AuctionDeal.seller_id==auction.seller_id,AuctionDeal.status=="received"))).scalar_one()
  return {"rating":round(sum(rows)/len(rows),2) if rows else None,"review_count":len(rows),"completed_deals":completed}

@app.post("/api/deals/{deal_id}/evidence",status_code=201)
async def upload_deal_evidence(deal_id:int,file:UploadFile=File(...),x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 if file.content_type not in {"image/jpeg","image/png","image/webp","application/pdf"}: raise HTTPException(415,"Evidence must be JPG, PNG, WEBP or PDF")
 raw=await file.read(10*1024*1024+1)
 if len(raw)>10*1024*1024: raise HTTPException(413,"Evidence must be 10 MB or smaller")
 if not raw: raise HTTPException(400,"Evidence file is empty")
 async with Session() as s:
  deal=await s.get(AuctionDeal,deal_id)
  if not deal: raise HTTPException(404,"Deal not found")
  deal_participant(deal,uid)
  if deal.status!="disputed": raise HTTPException(409,"Evidence can only be added to a disputed deal")
  evidence=DealEvidence(deal_id=deal_id,uploader_id=uid,filename=(file.filename or "evidence")[:180],content_type=file.content_type,data=raw)
  s.add(evidence); await s.flush()
  s.add(DealEvent(deal_id=deal_id,actor_id=uid,event_type="evidence_added",details=f"Evidence #{evidence.id} uploaded"))
  await s.commit()
  return {"id":evidence.id,"filename":evidence.filename,"content_type":evidence.content_type,"created_at":evidence.created_at.isoformat()}

@app.get("/api/deals/{deal_id}/evidence")
async def list_deal_evidence(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=await s.get(AuctionDeal,deal_id)
  if not deal: raise HTTPException(404,"Deal not found")
  deal_participant(deal,uid)
  rows=(await s.execute(select(DealEvidence).where(DealEvidence.deal_id==deal_id).order_by(DealEvidence.created_at.asc()))).scalars().all()
  return {"items":[{"id":x.id,"filename":x.filename,"content_type":x.content_type,"created_at":x.created_at.isoformat(),"download_url":f"/api/deals/{deal_id}/evidence/{x.id}"} for x in rows]}

@app.get("/api/deals/{deal_id}/evidence/{evidence_id}")
async def download_deal_evidence(deal_id:int,evidence_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=await s.get(AuctionDeal,deal_id)
  if not deal: raise HTTPException(404,"Deal not found")
  if uid not in (deal.buyer_id,deal.seller_id): require_admin(uid)
  item=await s.get(DealEvidence,evidence_id)
  if not item or item.deal_id!=deal_id: raise HTTPException(404,"Evidence not found")
  safe_name=re.sub(r"[^A-Za-z0-9._-]","_",item.filename)[:120] or "evidence"
  return StreamingResponse(io.BytesIO(item.data),media_type=item.content_type,headers={"Content-Disposition":f'attachment; filename="{safe_name}"',"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

@app.get("/api/admin/overview")
async def admin_overview(x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 async with Session() as s:
  disputed=(await s.execute(select(func.count(AuctionDeal.id)).where(AuctionDeal.status=="disputed"))).scalar_one()
  open_reports=(await s.execute(select(func.count(AuctionReport.id)).where(AuctionReport.status=="open"))).scalar_one()
  active=(await s.execute(select(func.count(Auction.id)).where(Auction.status=="active"))).scalar_one()
  ledger=(await s.execute(select(FinanceLedger).order_by(FinanceLedger.created_at.desc()).limit(100))).scalars().all()
  return {"disputed_deals":disputed,"open_reports":open_reports,"active_auctions":active,"ledger":[{"id":x.id,"type":x.entry_type,"amount":str(x.amount),"currency":x.currency,"status":x.status,"reference_id":x.reference_id,"created_at":x.created_at.isoformat()} for x in ledger],"commission_bps":int(os.getenv("PLATFORM_COMMISSION_BPS","0"))}

@app.get("/api/admin/disputes")
async def admin_disputes(x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 async with Session() as s:
  rows=(await s.execute(select(AuctionDeal,Auction).join(Auction,Auction.id==AuctionDeal.auction_id).where(AuctionDeal.status=="disputed").order_by(AuctionDeal.updated_at.asc()))).all()
  result=[]
  for deal,auction in rows:
   evidence=(await s.execute(select(DealEvidence).where(DealEvidence.deal_id==deal.id))).scalars().all()
   result.append({"deal_id":deal.id,"auction_id":auction.id,"title":auction.title,"buyer_id":deal.buyer_id,"seller_id":deal.seller_id,"amount":str(deal.amount),"currency":deal.currency,"reason":deal.dispute_reason,"evidence":[{"id":x.id,"filename":x.filename,"content_type":x.content_type} for x in evidence],"updated_at":deal.updated_at.isoformat()})
  return {"items":result}

@app.post("/api/admin/deals/{deal_id}/resolve")
async def admin_resolve_dispute(deal_id:int,payload:AdminDisputeResolution,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 if contains_off_platform_contact(payload.note): raise HTTPException(422,"Contact details and external links are not allowed")
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if deal.status!="disputed": raise HTTPException(409,"Deal is not under dispute")
  if deal.payment_status=="funded": raise HTTPException(409,"Funded escrow disputes require the audited on-chain resolution workflow")
  deal.status=payload.decision; deal.updated_at=datetime.now(timezone.utc)
  if payload.decision=="received" and not deal.received_at: deal.received_at=deal.updated_at
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="admin_dispute_resolved",details=f"{payload.decision}: {payload.note.strip()}"))
  await s.commit()
  await notify_telegram(deal.buyer_id,f"OneStop support resolved dispute #{deal.id}: {payload.decision}.")
  await notify_telegram(deal.seller_id,f"OneStop support resolved dispute #{deal.id}: {payload.decision}.")
  return {"ok":True,"status":deal.status,"funds_moved":False}


@app.post("/api/auctions/{auction_id}/report",status_code=201)
async def report_auction(auction_id:int,payload:AuctionReportCreate,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 reason=payload.reason.strip()
 if contains_off_platform_contact(reason): raise HTTPException(422,"Contact details and external links are not allowed")
 async with Session() as s:
  auction=await s.get(Auction,auction_id)
  if not auction: raise HTTPException(404,"Auction not found")
  if auction.seller_id==uid: raise HTTPException(403,"You cannot report your own listing")
  existing=(await s.execute(select(AuctionReport).where(AuctionReport.auction_id==auction_id,AuctionReport.reporter_id==uid))).scalar_one_or_none()
  if existing: raise HTTPException(409,"You have already reported this listing")
  report=AuctionReport(auction_id=auction_id,reporter_id=uid,reason=reason)
  s.add(report); await s.commit(); await s.refresh(report)
  return {"ok":True,"report_id":report.id,"status":report.status}

@app.get("/api/admin/reports")
async def admin_reports(x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 async with Session() as s:
  rows=(await s.execute(select(AuctionReport,Auction).join(Auction,Auction.id==AuctionReport.auction_id).where(AuctionReport.status=="open").order_by(AuctionReport.created_at.asc()))).all()
  return {"items":[{"id":r.id,"auction_id":a.id,"title":a.title,"seller_id":a.seller_id,"reporter_id":r.reporter_id,"reason":r.reason,"status":r.status,"created_at":r.created_at.isoformat()} for r,a in rows]}

@app.post("/api/admin/reports/{report_id}/resolve")
async def resolve_auction_report(report_id:int,payload:AdminReportResolution,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 if contains_off_platform_contact(payload.note): raise HTTPException(422,"Invalid moderation note")
 async with Session() as s:
  report=(await s.execute(select(AuctionReport).where(AuctionReport.id==report_id).with_for_update())).scalar_one_or_none()
  if not report: raise HTTPException(404,"Report not found")
  if report.status!="open": raise HTTPException(409,"Report is already resolved")
  auction=(await s.execute(select(Auction).where(Auction.id==report.auction_id).with_for_update())).scalar_one_or_none()
  if payload.decision=="block":
   if not auction: raise HTTPException(404,"Auction not found")
   if auction.status not in ("active","pending_payment","blocked"): raise HTTPException(409,"Only active or pending listings can be moderated")
   auction.status="blocked"
  report.status="actioned" if payload.decision=="block" else "dismissed"
  await s.commit()
  return {"ok":True,"status":report.status,"auction_status":auction.status if auction else None}

@app.post("/api/admin/auctions/{auction_id}/block")
async def admin_block_auction(auction_id:int,payload:EvidenceNote,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data); require_admin(uid)
 if contains_off_platform_contact(payload.note): raise HTTPException(422,"Invalid moderation note")
 async with Session() as s:
  auction=(await s.execute(select(Auction).where(Auction.id==auction_id).with_for_update())).scalar_one_or_none()
  if not auction: raise HTTPException(404,"Auction not found")
  if auction.status not in ("active","pending_payment","blocked"): raise HTTPException(409,"Only active or pending listings can be moderated")
  auction.status="blocked"
  await s.commit()
  return {"ok":True,"status":"blocked"}

@app.post("/api/deals/{deal_id}/review",status_code=201)
async def review_deal(deal_id:int,payload:DealReviewCreate,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 comment=payload.comment.strip()
 if comment and contains_off_platform_contact(comment):
  raise HTTPException(422,"Contact details and external links are not allowed in reviews")
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if uid not in (deal.buyer_id,deal.seller_id): raise HTTPException(403,"Only deal participants can leave a review")
  if deal.status!="received": raise HTTPException(409,"Reviews are available after the buyer confirms receipt")
  existing=(await s.execute(select(DealReview).where(DealReview.deal_id==deal_id,DealReview.reviewer_id==uid))).scalar_one_or_none()
  if existing: raise HTTPException(409,"You have already reviewed this deal")
  review=DealReview(deal_id=deal_id,reviewer_id=uid,reviewee_id=deal.seller_id if uid==deal.buyer_id else deal.buyer_id,rating=payload.rating,comment=comment)
  s.add(review)
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="review_submitted",details=f"Rating: {payload.rating}/5"))
  await s.commit()
  return {"ok":True,"rating":payload.rating,"review_submitted":True}

@app.post("/api/deals/{deal_id}/dispute")
async def dispute_deal(deal_id:int,payload:DealDispute,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 if contains_off_platform_contact(payload.reason):
  raise HTTPException(422,"Contact details and external links are not allowed in dispute messages")
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if uid not in (deal.buyer_id,deal.seller_id): raise HTTPException(403,"You are not a participant in this deal")
  if deal.status=="disputed": raise HTTPException(409,"This deal is already under review")
  # Keep disputes available throughout fulfillment so escrow release can be frozen.
  if deal.status not in ("winner_selected","seller_confirmed","delivery_agreed","shipped","received","cancellation_requested"): raise HTTPException(409,"Deal cannot be disputed in its current state")
  deal.status="disputed"
  deal.dispute_reason=payload.reason.strip()
  deal.updated_at=datetime.now(timezone.utc)
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="dispute_opened",details=payload.reason.strip()))
  await s.commit()
  other=deal.seller_id if uid==deal.buyer_id else deal.buyer_id
  await notify_telegram(other,"A dispute was opened for a OneStop Auction deal. Open your profile to review it.")
  return {"ok":True,"status":deal.status}

@app.get("/api/deals/{deal_id}/conversation")
async def deal_conversation(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=await s.get(AuctionDeal,deal_id)
  if not deal: raise HTTPException(404,"Deal not found")
  if uid not in (deal.buyer_id,deal.seller_id): raise HTTPException(403,"You are not a participant in this deal")
  messages=(await s.execute(select(DealMessage).where(DealMessage.deal_id==deal_id).order_by(DealMessage.created_at.asc()).limit(200))).scalars().all()
  events=(await s.execute(select(DealEvent).where(DealEvent.deal_id==deal_id).order_by(DealEvent.created_at.asc()).limit(100))).scalars().all()
  return {
   "messages":[{"id":m.id,"body":m.body,"sender":"you" if m.sender_id==uid else "other","created_at":m.created_at.isoformat()} for m in messages],
   "events":[{"id":e.id,"type":e.event_type,"actor":"system" if e.actor_id is None else ("you" if e.actor_id==uid else "other"),"details":e.details,"created_at":e.created_at.isoformat()} for e in events],
   "evidence":[{"id":x.id,"filename":x.filename,"content_type":x.content_type,"download_url":f"/api/deals/{deal_id}/evidence/{x.id}"} for x in (await s.execute(select(DealEvidence).where(DealEvidence.deal_id==deal_id).order_by(DealEvidence.created_at.asc()))).scalars().all()]
  }

@app.post("/api/deals/{deal_id}/messages",status_code=201)
async def send_deal_message(deal_id:int,payload:DealMessageCreate,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 body=payload.body.strip()
 if not body: raise HTTPException(422,"Message cannot be empty")
 if contains_off_platform_contact(body):
  raise HTTPException(422,"Phone numbers, usernames, email addresses and external links are not allowed in deal chat")
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if uid not in (deal.buyer_id,deal.seller_id): raise HTTPException(403,"You are not a participant in this deal")
  message=DealMessage(deal_id=deal.id,sender_id=uid,body=body)
  s.add(message)
  await s.flush()
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="message_sent",details="Message sent"))
  await s.commit()
  await s.refresh(message)
  other=deal.seller_id if uid==deal.buyer_id else deal.buyer_id
  await notify_telegram(other,"New message in your OneStop Auction deal. Open the Mini App to reply.")
  return {"id":message.id,"body":message.body,"sender":"you","created_at":message.created_at.isoformat()}

def deal_participant(deal,uid):
 if uid not in (deal.buyer_id,deal.seller_id): raise HTTPException(403,"You are not a participant in this deal")

def apply_delivery_terms(deal,uid,payload):
 # Any edit invalidates the other participant's prior acceptance. Acceptance is
 # bound to the exact current terms, not merely to the fact that terms existed.
 deal.delivery_method=payload.method.strip()
 deal.delivery_cost=payload.cost.strip()
 deal.delivery_notes=payload.notes.strip()
 deal.delivery_accepted_buyer=1 if uid==deal.buyer_id else 0
 deal.delivery_accepted_seller=1 if uid==deal.seller_id else 0
 deal.status="seller_confirmed"
 deal.updated_at=datetime.now(timezone.utc)

@app.post("/api/deals/{deal_id}/delivery-terms")
async def set_delivery_terms(deal_id:int,payload:DeliveryTerms,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 if any(contains_off_platform_contact(v) for v in (payload.method,payload.cost,payload.notes)): raise HTTPException(422,"Contact details and external links are not allowed")
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  deal_participant(deal,uid)
  if deal.status not in ("seller_confirmed","delivery_agreed"): raise HTTPException(409,"Delivery terms cannot be changed in this deal state")
  apply_delivery_terms(deal,uid,payload)
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="delivery_terms_proposed",details="Delivery terms updated"))
  await s.commit()
  other=deal.seller_id if uid==deal.buyer_id else deal.buyer_id
  await notify_telegram(other,"Delivery terms were updated in your OneStop Auction deal. Review and accept them in the Mini App.")
  return {"ok":True,"status":deal.status}

@app.post("/api/deals/{deal_id}/delivery-terms/accept")
async def accept_delivery_terms(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  deal_participant(deal,uid)
  if deal.status not in ("seller_confirmed","delivery_agreed") or not deal.delivery_method: raise HTTPException(409,"No delivery terms are available to accept")
  if uid==deal.buyer_id: deal.delivery_accepted_buyer=1
  else: deal.delivery_accepted_seller=1
  if deal.delivery_accepted_buyer and deal.delivery_accepted_seller: deal.status="delivery_agreed"
  deal.updated_at=datetime.now(timezone.utc)
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="delivery_terms_accepted",details="Delivery terms accepted"))
  await s.commit()
  return {"ok":True,"status":deal.status}

@app.post("/api/deals/{deal_id}/ship")
async def mark_deal_shipped(deal_id:int,payload:TrackingUpdate,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 if contains_off_platform_contact(payload.reference): raise HTTPException(422,"Tracking reference cannot contain contact details or links")
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if uid!=deal.seller_id: raise HTTPException(403,"Only the seller can mark an item as shipped")
  if deal.status!="delivery_agreed": raise HTTPException(409,"Both participants must accept delivery terms first")
  if deal.payment_status!="funded": raise HTTPException(409,"Shipping is locked until the secure escrow payment is verified on-chain")
  deal.tracking_reference=payload.reference.strip(); deal.status="shipped"; deal.shipped_at=datetime.now(timezone.utc); deal.updated_at=deal.shipped_at
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="item_shipped",details="Seller marked item as shipped"))
  await s.commit()
  await notify_telegram(deal.buyer_id,"The seller marked your OneStop Auction item as shipped. Check the tracking reference in your deal.")
  return {"ok":True,"status":deal.status}

@app.post("/api/deals/{deal_id}/received")
async def confirm_deal_received(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  if uid!=deal.buyer_id: raise HTTPException(403,"Only the buyer can confirm receipt")
  if deal.payment_status!="funded": raise HTTPException(409,"Receipt confirmation is locked until escrow funding is independently verified")
  if deal.status!="shipped": raise HTTPException(409,"Item must be marked as shipped first")
  deal.status="received"; deal.received_at=datetime.now(timezone.utc); deal.updated_at=deal.received_at
  commission_bps=max(0,min(10000,int(os.getenv("PLATFORM_COMMISSION_BPS","0"))))
  if commission_bps:
   commission=(Decimal(str(deal.amount))*Decimal(commission_bps)/Decimal(10000)).quantize(Decimal("0.00000001"))
   if commission>0: s.add(FinanceLedger(source_key=f"deal_commission:{deal.id}",entry_type="deal_commission_accrual",amount=commission,currency=deal.currency,status="accrued",reference_id=deal.id))
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="item_received",details="Buyer confirmed receipt"))
  await s.commit()
  await notify_telegram(deal.seller_id,"The buyer confirmed receipt of the OneStop Auction item.")
  return {"ok":True,"status":deal.status,"payment_enabled":False}

@app.post("/api/deals/{deal_id}/cancel/request")
async def request_deal_cancellation(deal_id:int,payload:CancellationRequest,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 if contains_off_platform_contact(payload.reason): raise HTTPException(422,"Contact details and external links are not allowed")
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  deal_participant(deal,uid)
  if deal.payment_status=="funded": raise HTTPException(409,"Funded escrow cannot use standard cancellation; open a dispute or use the escrow refund flow")
  if deal.status not in ("winner_selected","seller_confirmed","delivery_agreed"): raise HTTPException(409,"Deal cannot be cancelled through the standard flow")
  deal.status="cancellation_requested"; deal.cancellation_requested_by=uid; deal.cancellation_reason=payload.reason.strip(); deal.updated_at=datetime.now(timezone.utc)
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="cancellation_requested",details=payload.reason.strip()))
  await s.commit()
  other=deal.seller_id if uid==deal.buyer_id else deal.buyer_id
  await notify_telegram(other,"A cancellation was requested for your OneStop Auction deal. Review it in the Mini App.")
  return {"ok":True,"status":deal.status}

@app.post("/api/deals/{deal_id}/cancel/accept")
async def accept_deal_cancellation(deal_id:int,x_telegram_init_data:Optional[str]=Header(default=None)):
 uid=telegram_user(x_telegram_init_data)
 async with Session() as s:
  deal=(await s.execute(select(AuctionDeal).where(AuctionDeal.id==deal_id).with_for_update())).scalar_one_or_none()
  if not deal: raise HTTPException(404,"Deal not found")
  deal_participant(deal,uid)
  if deal.payment_status=="funded": raise HTTPException(409,"Funded escrow cannot use standard cancellation; use the audited escrow refund workflow")
  if deal.status!="cancellation_requested" or deal.cancellation_requested_by==uid: raise HTTPException(409,"Only the other participant can accept this cancellation")
  deal.status="cancelled"; deal.updated_at=datetime.now(timezone.utc)
  s.add(DealEvent(deal_id=deal.id,actor_id=uid,event_type="deal_cancelled",details="Both participants accepted cancellation"))
  await s.commit()
  return {"ok":True,"status":deal.status,"refund_status":"not_applicable_payment_not_enabled"}

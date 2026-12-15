"""Database models (SQLAlchemy 2). SQLite by default; PostgreSQL/PostGIS via DATABASE_URL in production."""
import datetime as dt, json
from sqlalchemy import create_engine, String, Integer, Float, Boolean, DateTime, Text, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from . import config

engine = create_engine(config.DATABASE_URL, connect_args={"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {})
Session = sessionmaker(engine, expire_on_commit=False)
now = lambda: dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase): pass


class Research(Base):                                                       # de-identified silent-mode records (no personal data)
    __tablename__ = "research"
    sid: Mapped[str] = mapped_column(String(40), primary_key=True)
    t: Mapped[float] = mapped_column(Float)
    data: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    outcome_src: Mapped[str | None] = mapped_column(String(30), nullable=True)
    outcome_t: Mapped[float | None] = mapped_column(Float, nullable=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(20), default="citizen")       # citizen | driver | dispatcher | hospital | admin
    name: Mapped[str] = mapped_column(String(120), default="")
    hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    ambulance_id: Mapped[int | None] = mapped_column(ForeignKey("ambulances.id"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Otp(Base):
    __tablename__ = "otps"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)
    code_hash: Mapped[str] = mapped_column(String(128))
    expires: Mapped[dt.datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class Ambulance(Base):
    __tablename__ = "ambulances"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    type: Mapped[str] = mapped_column(String(5), default="BLS")             # ALS | BLS
    district: Mapped[str] = mapped_column(String(60), default="")
    base_lat: Mapped[float] = mapped_column(Float); base_lon: Mapped[float] = mapped_column(Float)
    lat: Mapped[float] = mapped_column(Float); lon: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="available")    # available | assigned | off_duty
    last_gps: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(40), default="")
    lat: Mapped[float] = mapped_column(Float); lon: Mapped[float] = mapped_column(Float)
    icu_total: Mapped[int] = mapped_column(Integer, default=0); icu_free: Mapped[int] = mapped_column(Integer, default=0)
    vent_free: Mapped[int] = mapped_column(Integer, default=0); beds_free: Mapped[int] = mapped_column(Integer, default=0)
    cap_trauma: Mapped[bool] = mapped_column(Boolean, default=False); cap_cardiology: Mapped[bool] = mapped_column(Boolean, default=False)
    cap_neurology: Mapped[bool] = mapped_column(Boolean, default=False); cap_gynecology: Mapped[bool] = mapped_column(Boolean, default=False)
    accepting: Mapped[bool] = mapped_column(Boolean, default=True)
    status_updated: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(80), default="")


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)            # client-generated id (idempotent retries)
    created: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    lat: Mapped[float] = mapped_column(Float); lon: Mapped[float] = mapped_column(Float)
    address: Mapped[str] = mapped_column(Text, default="")
    cond: Mapped[str] = mapped_column(String(120), default="unknown"); sev: Mapped[str] = mapped_column(String(20), default="unknown")
    need_spec: Mapped[str] = mapped_column(String(20), default="general")
    need_icu: Mapped[bool] = mapped_column(Boolean, default=False); need_als: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(24), default="new", index=True)   # new|assigned|en_route|on_scene|transporting|at_hospital|closed|cancelled|no_ambulance|hospital_notified
    ambulance_id: Mapped[int | None] = mapped_column(ForeignKey("ambulances.id"), nullable=True)
    hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    policy: Mapped[str] = mapped_column(String(4), default="")
    eta_min: Mapped[float | None] = mapped_column(Float, nullable=True); eta_src: Mapped[str] = mapped_column(String(30), default="")
    payload: Mapped[str] = mapped_column(Text, default="{}")                  # original request (contacts kept here; personal data)
    times: Mapped[str] = mapped_column(Text, default="{}")                    # status -> ISO time
    def p(self): return json.loads(self.payload or "{}")
    def t(self): return json.loads(self.times or "{}")


class PreAlert(Base):
    __tablename__ = "prealerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id"), index=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="pending")       # pending | accepted | declined | expired | superseded
    created: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    responded: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    bed_hold_until: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    reason: Mapped[str] = mapped_column(String(200), default="")


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    t: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    actor: Mapped[str] = mapped_column(String(60), default="system")
    action: Mapped[str] = mapped_column(String(60)); entity: Mapped[str] = mapped_column(String(80), default="")
    detail: Mapped[str] = mapped_column(Text, default="{}")


def audit(s, actor, action, entity="", **detail): s.add(Audit(actor=str(actor), action=action, entity=str(entity), detail=json.dumps(detail, default=str)))


def init(): Base.metadata.create_all(engine)

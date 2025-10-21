\
import os
import datetime as dt
from flask import Flask, render_template, redirect, url_for, request, flash, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, current_user, UserMixin
from flask_bcrypt import Bcrypt
from sqlalchemy import func
import pandas as pd

def make_app():
    app = Flask(__name__, static_folder='static', template_folder='templates')
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-change-me')
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        app.config['SQLALCHEMY_DATABASE_URI'] = "sqlite:///dashboard.db"
    else:
        if db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql+psycopg2://", 1)
        app.config['SQLALCHEMY_DATABASE_URI'] = db_url
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    return app

app = make_app()
db = SQLAlchemy(app)
login_manager = LoginManager(app)
bcrypt = Bcrypt(app)
login_manager.login_view = 'login'

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(50), default="user")
    def set_password(self, pw): self.password_hash = bcrypt.generate_password_hash(pw).decode('utf-8')
    def check_password(self, pw): return bcrypt.check_password_hash(self.password_hash, pw)

class Metric(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False)
    store_id = db.Column(db.Integer, nullable=False)
    store_name = db.Column(db.String(120))
    market = db.Column(db.String(120))
    ad = db.Column(db.String(120))
    msd = db.Column(db.String(120))
    plans_sold = db.Column(db.Integer)
    net_plan_growth = db.Column(db.Integer)
    conversion_rate = db.Column(db.Float)
    promo_conversion_rate = db.Column(db.Float)
    avg_plan_sold = db.Column(db.Float)
    current_members = db.Column(db.Integer)
    revenue = db.Column(db.Float)
    revenue_budget = db.Column(db.Float)
    labor_pct = db.Column(db.Float)
    reviews = db.Column(db.Integer)
    phone_capture_rate = db.Column(db.Float)
    fleet_revenue = db.Column(db.Float)
    drive_up_revenue = db.Column(db.Float)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.before_first_request
def init_db():
    db.create_all()
    if not User.query.first():
        admin = User(email="admin@example.com", role="admin")
        admin.set_password("ChangeMe123!")
        db.session.add(admin)
        db.session.commit()

@app.route("/")
@login_required
def index():
    market = request.args.get("market", "ALL")
    ad = request.args.get("ad", "ALL")
    month = request.args.get("month")

    q = db.session.query(Metric)
    if market and market != "ALL":
        q = q.filter(Metric.market == market)
    if ad and ad != "ALL":
        q = q.filter(Metric.ad == ad)
    if month:
        year, mon = map(int, month.split("-"))
        first_day = dt.date(year, mon, 1)
        last_day = dt.date(year+1,1,1)-dt.timedelta(days=1) if mon==12 else dt.date(year, mon+1, 1)-dt.timedelta(days=1)
        q = q.filter(Metric.date >= first_day, Metric.date <= last_day)
    rows = q.all()

    def ssum(vals): return float(sum(v for v in vals if v is not None))
    def savg(vals):
        arr = [v for v in vals if v is not None]
        return (sum(arr)/len(arr)) if arr else 0.0

    kpis = {
        "revenue": ssum([r.revenue for r in rows]),
        "budget": ssum([r.revenue_budget for r in rows]),
        "plans": ssum([r.plans_sold for r in rows]),
        "net_growth": ssum([r.net_plan_growth for r in rows]),
        "conv": savg([r.conversion_rate for r in rows]),
        "reviews": ssum([r.reviews for r in rows]),
        "fleet": ssum([r.fleet_revenue for r in rows]),
        "driveup": ssum([r.drive_up_revenue for r in rows]),
    }

    chart_q = db.session.query(
        func.strftime('%Y-%m', Metric.date).label('ym'),
        func.sum(Metric.revenue).label('rev'),
        func.sum(Metric.revenue_budget).label('bud')
    )
    if market and market != "ALL":
        chart_q = chart_q.filter(Metric.market == market)
    if ad and ad != "ALL":
        chart_q = chart_q.filter(Metric.ad == ad)
    chart_q = chart_q.group_by('ym').order_by('ym')
    data = chart_q.all()

    months = [d.ym for d in data]
    rev_vals = [float(d.rev or 0) for d in data]
    bud_vals = [float(d.bud or 0) for d in data]

    markets = ["ALL"] + [m[0] for m in db.session.query(Metric.market).distinct().order_by(Metric.market)]
    ads = ["ALL"] + [a[0] for a in db.session.query(Metric.ad).distinct().order_by(Metric.ad)]
    months_list = [m[0] for m in db.session.query(func.strftime('%Y-%m', Metric.date)).distinct().order_by(func.strftime('%Y-%m', Metric.date))]

    return render_template("dashboard.html",
                           market=market, ad=ad, month=month,
                           markets=markets, ads=ads, months=months_list,
                           kpis=kpis, chart_months=months, chart_rev=rev_vals, chart_bud=bud_vals)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        pw = request.form.get("password","")
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(pw):
            login_user(user)
            return redirect(url_for("index"))
        flash("Invalid credentials","danger")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route("/register", methods=["GET", "POST"])
@login_required
def register():
    if current_user.role != "admin":
        flash("Admins only.","warning")
        return redirect(url_for("index"))
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        pw = request.form.get("password","")
        role = request.form.get("role","user")
        if not email or not pw:
            flash("Email and password required.","danger")
        elif User.query.filter_by(email=email).first():
            flash("User already exists.","danger")
        else:
            u = User(email=email, role=role); u.set_password(pw)
            db.session.add(u); db.session.commit()
            flash("User created.","success")
            return redirect(url_for("register"))
    return render_template("register.html")

@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        file = request.files.get("file")
        if not file:
            flash("No file uploaded.","danger")
            return redirect(url_for("upload"))
        try:
            df = pd.read_csv(file)
        except Exception:
            file.stream.seek(0)
            try: df = pd.read_excel(file)
            except Exception as e:
                flash(f"Unsupported file: {e}","danger"); return redirect(url_for("upload"))
        required = ["Date","StoreID","StoreName","Market","AD","MSD","PlansSold","NetPlanGrowth","ConversionRate","PromoConversionRate","AvgPlanSold","CurrentMembers","Revenue","RevenueBudget","LaborPct","Reviews","PhoneCaptureRate","FleetRevenue","DriveUpRevenue"]
        missing = [c for c in required if c not in df.columns]
        if missing:
            flash("Missing columns: "+", ".join(missing),"danger")
            return redirect(url_for("upload"))
        def to_date(x):
            import pandas as pd
            try: return pd.to_datetime(x).date()
            except: return None
        df["Date"] = df["Date"].apply(to_date)
        df = df.dropna(subset=["Date"])
        count=0
        for _, row in df.iterrows():
            m = Metric(
                date=row["Date"], store_id=int(row["StoreID"]), store_name=str(row["StoreName"]),
                market=str(row["Market"]), ad=str(row["AD"]), msd=str(row["MSD"]),
                plans_sold=int(row["PlansSold"]), net_plan_growth=int(row["NetPlanGrowth"]),
                conversion_rate=float(row["ConversionRate"]), promo_conversion_rate=float(row["PromoConversionRate"]),
                avg_plan_sold=float(row["AvgPlanSold"]), current_members=int(row["CurrentMembers"]),
                revenue=float(row["Revenue"]), revenue_budget=float(row["RevenueBudget"]),
                labor_pct=float(row["LaborPct"]), reviews=int(row["Reviews"]),
                phone_capture_rate=float(row["PhoneCaptureRate"]), fleet_revenue=float(row["FleetRevenue"]),
                drive_up_revenue=float(row["DriveUpRevenue"]),
            )
            db.session.add(m); count+=1
        db.session.commit()
        flash(f"Uploaded {count} rows.","success")
        return redirect(url_for("index"))
    return render_template("upload.html")

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.root_path, 'static'),'favicon.ico', mimetype='image/vnd.microsoft.icon')

if __name__ == "__main__":
    with app.app_context(): db.create_all()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)))

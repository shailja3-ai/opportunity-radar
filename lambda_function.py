"""
Opportunity Radar API (single Lambda, Python 3.12)

Routes (via API Gateway HTTP API):
  GET  /opportunities      -> all opportunities
  POST /match              -> body: profile JSON -> eligible opportunities, nearest deadline first
  POST /subscribe          -> body: {email, name, language, profile} -> saves for reminders
Scheduled (EventBridge Scheduler, daily):
  event {"job": "reminders"} -> emails students about stages 7/3/1/0 days away

Env vars:
  OPP_TABLE   (default "Opportunities")
  REM_TABLE   (default "Reminders")
  REM_KEY     (default "reminder_id")  partition key name of reminder table
  SENDER_EMAIL  verified SES sender email
"""
import json
import os
import datetime
from decimal import Decimal

import boto3

ddb = boto3.resource("dynamodb")
OPP = ddb.Table(os.environ.get("OPP_TABLE", "Opportunities"))
REM = ddb.Table(os.environ.get("REM_TABLE", "Reminders"))
REM_KEY = os.environ.get("REM_KEY", "reminder_id")
SENDER = os.environ.get("SENDER_EMAIL", "")
ses = boto3.client("ses")

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
REMIND_DAYS = {7, 3, 1, 0}

STAGE_LABELS = {
    "form_open": {"en": "Applications open", "hi": "आवेदन शुरू"},
    "last_date": {"en": "Last date to apply", "hi": "आवेदन की अंतिम तिथि"},
    "admit_card": {"en": "Admit card release", "hi": "एडमिट कार्ड जारी"},
    "exam": {"en": "Exam date", "hi": "परीक्षा तिथि"},
    "result": {"en": "Result", "hi": "परिणाम"},
    "counselling": {"en": "Counselling", "hi": "काउंसलिंग"},
}


# ---------- helpers ----------
def _dec(o):
    if isinstance(o, Decimal):
        return int(o) if o == int(o) else float(o)
    raise TypeError


def resp(code, body):
    return {
        "statusCode": code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        },
        "body": json.dumps(body, default=_dec, ensure_ascii=False),
    }


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def scan_all(table):
    items, kw = [], {}
    while True:
        r = table.scan(**kw)
        items += r["Items"]
        if "LastEvaluatedKey" not in r:
            return items
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def today_ist():
    return datetime.datetime.now(IST).date()


# ---------- eligibility engine ----------
def is_eligible(opp, p):
    e = opp.get("eligibility", {})

    levels = e.get("levels")
    if levels and p.get("level") not in levels:
        return False

    if e.get("domicile") == "UK" and p.get("state") != "UK":
        return False

    cats = e.get("categories", ["ALL"])
    cat = p.get("category") or "GEN"
    if "ALL" not in cats and cat not in cats:
        return False

    gender = e.get("gender", "ANY")
    if gender != "ANY" and p.get("gender") != gender:
        return False

    max_inc, inc = e.get("maxIncome"), num(p.get("income"))
    if max_inc is not None and inc is not None and inc > float(max_inc):
        return False

    min_pct, pct = e.get("minPercentage"), num(p.get("percentage"))
    if min_pct is not None and pct is not None:
        req = min_pct.get(cat, min_pct.get("GEN", 0)) if isinstance(min_pct, dict) else min_pct
        if pct < float(req):
            return False

    degrees = e.get("degrees")
    if degrees and "ANY" not in degrees and p.get("degree") and p["degree"] not in degrees:
        return False

    subjects = e.get("requiredSubjects") or []
    if subjects and not set(subjects) <= set(p.get("subjects") or []):
        return False

    return True


def next_stage(opp):
    today = today_ist()
    upcoming = []
    for s in opp.get("stages", []):
        d = s.get("date")
        if not d:
            continue
        dt = datetime.date.fromisoformat(d)
        if dt >= today:
            upcoming.append((dt, s))
    if not upcoming:
        return None
    dt, s = min(upcoming, key=lambda x: x[0])
    return {"stage": s["stage"], "date": s["date"], "daysLeft": (dt - today).days}


def match(profile):
    out = []
    goals = set(profile.get("goals") or [])
    for opp in scan_all(OPP):
        if not is_eligible(opp, profile):
            continue
        opp["next"] = next_stage(opp)
        opp["goalMatch"] = bool(goals & set(opp.get("goal") or []))
        out.append(opp)
    # goal matches first, then nearest upcoming deadline, closed ones last
    out.sort(key=lambda o: (not o["goalMatch"], o["next"] is None,
                            o["next"]["daysLeft"] if o["next"] else 9999))
    return out


# ---------- reminders ----------
def send_email(to, subject, body):
    ses.send_email(
        Source=SENDER,
        Destination={"ToAddresses": [to]},
        Message={"Subject": {"Data": subject, "Charset": "UTF-8"},
                 "Body": {"Text": {"Data": body, "Charset": "UTF-8"}}},
    )


def run_reminders():
    today = today_ist()
    opps = scan_all(OPP)
    sent_count = 0
    for user in scan_all(REM):
        email = user[REM_KEY]
        lang = user.get("language", "en")
        profile = user.get("profile", {})
        already = set(user.get("remindersSent") or [])
        new_sent = []
        for opp in opps:
            if not is_eligible(opp, profile):
                continue
            for s in opp.get("stages", []):
                if not s.get("date"):
                    continue
                days = (datetime.date.fromisoformat(s["date"]) - today).days
                key = f'{opp["opportunity_id"]}#{s["stage"]}#{days}'
                if days not in REMIND_DAYS or key in already:
                    continue
                name = opp["name"].get(lang, opp["name"]["en"])
                label = STAGE_LABELS.get(s["stage"], {}).get(lang, s["stage"])
                if lang == "hi":
                    subject = f"{name}: {label} — {days} दिन बाकी"
                    body = (f"नमस्ते {user.get('name', '')},\n\n{name}\n{label}: {s['date']}\n"
                            f"{days} दिन बाकी हैं।\n\nआधिकारिक लिंक: {opp.get('officialUrl', '')}\n\n— Opportunity Radar")
                else:
                    subject = f"{name}: {label} in {days} day(s)"
                    body = (f"Hi {user.get('name', '')},\n\n{name}\n{label}: {s['date']}\n"
                            f"{days} day(s) left.\n\nOfficial link: {opp.get('officialUrl', '')}\n\n— Opportunity Radar")
                send_email(email, subject, body)
                new_sent.append(key)
                sent_count += 1
        if new_sent:
            REM.update_item(
                Key={REM_KEY: email},
                UpdateExpression="SET remindersSent = list_append(if_not_exists(remindersSent, :e), :n)",
                ExpressionAttributeValues={":e": [], ":n": new_sent},
            )
    return sent_count


# ---------- router ----------
def lambda_handler(event, context):
    # Daily scheduled job: a manual test event {"job": "reminders"}
    # or the EventBridge schedule (its events have source "aws.events")
    if event.get("job") == "reminders" or event.get("source") == "aws.events":
        return {"sent": run_reminders()}

    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    if method == "OPTIONS":
        return resp(200, {})

    try:
        body = json.loads(event.get("body") or "{}", parse_float=Decimal)
    except json.JSONDecodeError:
        return resp(400, {"error": "Invalid JSON"})

    if method == "GET" and path.endswith("/opportunities"):
        return resp(200, scan_all(OPP))

    if method == "POST" and path.endswith("/match"):
        return resp(200, match(body))

    if method == "POST" and path.endswith("/subscribe"):
        email = (body.get("email") or "").strip().lower()
        if "@" not in email:
            return resp(400, {"error": "Valid email required"})
        REM.put_item(Item={
            REM_KEY: email,
            "name": body.get("name", ""),
            "language": body.get("language", "en"),
            "profile": body.get("profile", {}),
            "createdAt": datetime.datetime.now(IST).isoformat(),
        })
        # Welcome email right away, so the student knows reminders are on
        emailed = False
        if SENDER:
            name = body.get("name", "")
            try:
                if body.get("language") == "hi":
                    send_email(email, "Opportunity Radar: रिमाइंडर चालू हो गए",
                               f"नमस्ते {name},\n\nआपके रिमाइंडर चालू हैं। जिन परीक्षाओं और छात्रवृत्तियों के लिए आप पात्र हैं, "
                               "उनकी अंतिम तिथि से 7, 3 और 1 दिन पहले और उसी दिन हम आपको ईमेल भेजेंगे।\n\n— Opportunity Radar")
                else:
                    send_email(email, "Opportunity Radar: your reminders are on",
                               f"Hi {name},\n\nYour reminders are on. We will email you 7, 3 and 1 day before, and on the day of, "
                               "each deadline for the exams and scholarships you are eligible for.\n\n— Opportunity Radar")
                emailed = True
            except Exception as e:  # e.g. SES sandbox: recipient not verified yet
                print(f"Welcome email not sent to {email}: {e}")
        return resp(200, {"ok": True, "emailed": emailed})

    return resp(404, {"error": "Not found"})

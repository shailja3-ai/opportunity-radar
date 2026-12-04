# Opportunity Radar

**Every exam and scholarship you are eligible for, before the last date, in your language.**

Built by Team **Pahad2Cloud** (Shailja Negi and Dikshant Khugshal) for the Campus to Cloud Hackathon sponsored by AWS, Techfest 2026-27.

## Live app

- AWS Amplify: https://main.d163m29cdro095.amplifyapp.com
- GitHub Pages: https://shailja3-ai.github.io/opportunity-radar/

## The problem

Students miss exams and scholarships they qualify for because the information is scattered across NSP, NTA, UKPSC, UKSSSC, state department sites and long English PDFs. We have lived this: one of us missed the CUET-PG deadline, the other missed NIMCET, and friends from hill districts of Uttarakhand missed entrance exams and scholarships for lack of timely guidance.

## What it does

1. A student fills one short profile: class or course, category, domicile state, gender, family income, percentage, subjects and goals.
2. The eligibility engine checks the profile against each opportunity's rules and keeps only the matches.
3. Results are sorted by the student's goals, then by the nearest deadline.
4. Each card shows the status, the next date with a days-left countdown, a "How to prepare" tip, and the official link.
5. One toggle switches the whole app between English and Hindi. Garhwali and Kumaoni are coming soon.
6. Email reminders before each deadline are coming soon (the sign-up and reminder logic is built; sending is being switched on).
7. Open, Upcoming and Closed are worked out from today's date, so a status never goes stale.

The current dataset covers 20 opportunities: 10 for Uttarakhand and 10 for all of India, for school students, college students and job seekers.

## Architecture

![Architecture diagram](architecture-diagram.png)

| AWS service | Role |
| --- | --- |
| AWS Amplify Hosting | Hosts the website over HTTPS |
| AWS Lambda (Python 3.12) + Function URL | Eligibility engine and API (`/match`, `/subscribe`, `/opportunities`) |
| Amazon DynamoDB | `Opportunities` table (schemes, rules, dates, Hindi/English text) and `Reminders` table (sign-ups) |
| AWS CloudShell | Loaded the dataset with `setup_db.py` |

Planned: daily reminder emails with Amazon EventBridge Scheduler and Amazon SES.

## Files

| File | What it is |
| --- | --- |
| `index.html` | The whole frontend: form, result cards, filters, English/Hindi toggle |
| `lambda_function.py` | The backend Lambda: eligibility engine, sign-ups, reminder job |
| `seed_data.json` | The 20 opportunities with eligibility rules and bilingual text |
| `setup_db.py` | Loads `seed_data.json` into DynamoDB (run in AWS CloudShell) |

## What's next

- Switch on daily reminder emails (EventBridge + SES).
- Let an admin upload an official notice PDF and use Amazon Bedrock to extract dates, fees and eligibility.
- Add Garhwali and Kumaoni (buttons already in the app, marked "coming soon"), then more states and languages.

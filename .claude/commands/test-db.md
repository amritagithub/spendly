---
description: Get expenses for a specific user for a specific category
argument-hint: "<user_id> <category>"
allowed-tools: Read, Bash(python3:*)
---

Read database/db.py to understand the expenses table 
schema, the db connection pattern, and the database 
file name.

User input: $ARGUMENTS

## Step 1 — Parse arguments

Extract from $ARGUMENTS:
- user_id — integer
- category — string, Category of the expense

If any argument is missing or not a valid integer or string, stop and say:
"Usage: /seed-expenses <user_id> <category>
Example: /seed-expenses 1 50 6"

## Step 2 — Verify user exists

Before generating anything, confirm the user_id exists 
in the users table. If not, stop and say:
"No user found with id <user_id>."

## Step 3 — Generate and insert expenses

Run this sql script and in the console print the result:

1. SELECT * FROM expenses where user_id=<user_id> and Category ="<category>"
atting in SQL

## Step 4 — Confirm

Print:
- How many rows were returned
- All the matching records
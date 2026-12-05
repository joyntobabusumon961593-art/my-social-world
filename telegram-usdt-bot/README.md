# USDT Earning Telegram Bot

Starter bot with Daily Bonus, one-time referral rewards, balance tracking, and manual USDT withdrawal review.

## Features
- `/start` with referral deep link (`?start=USER_ID`)
- `/daily` once per Bangladesh calendar day
- `/balance`, `/referrals`, `/withdraw`
- Admin-only `/pending`, `/approve ID`, `/reject ID`, `/paid ID TXID`
- SQLite persistence; withdrawal rejection refunds the balance

## Setup
1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Find your numeric Telegram user ID using a trusted ID bot; set it as `ADMIN_ID`.
3. Deploy this folder as a Python worker (for example on Render), configure the environment variables from `.env.example`, and attach persistent disk storage for `DB_PATH`.
4. Set `USDT_NETWORK` to the exact network you will support. The default is TRC20; do not accept deposits/withdrawals on a different network.

## Important
- Bonus amounts and minimum withdrawal are sample values. Change them only after you have a real, sustainable funding source.
- This bot records balances and withdrawal requests; it does **not** send USDT automatically.
- Admin approval is not proof of payment. After manually sending funds, use `/paid ID TXID` to record the transaction.
- Never commit `.env`, bot tokens, wallet private keys, or seed phrases.
- Before public launch, add anti-abuse controls, rate limits, audit logs, backups, and clear terms/privacy/refund policies.

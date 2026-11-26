# 01: Accounts and sign-in

**What to build:** An analyst registers, signs in and out, and sees only their own Filings and Answers. The first account keeps everything uploaded before accounts existed.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Every Filing, job, Question and Answer route answers 401 without a valid session
- [x] Register, sign in, sign out and "who am I" work from the web app
- [x] The first account takes over the default user; later ones start empty
- [x] Registration can be closed by config
- [x] Passwords are stored hashed; tampered and expired tokens are refused
- [x] The Eval script still runs, as the default user

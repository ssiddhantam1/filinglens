# 01: Accounts and sign-in

**What to build:** An analyst registers, signs in and out, and sees only their own Filings and Answers. The first account keeps everything uploaded before accounts existed.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Every Filing, job, Question and Answer route answers 401 without a valid session
- [ ] Register, sign in, sign out and "who am I" work from the web app
- [ ] The first account takes over the default user; later ones start empty
- [ ] Registration can be closed by config
- [ ] Passwords are stored hashed; tampered and expired tokens are refused
- [ ] The Eval script still runs, as the default user

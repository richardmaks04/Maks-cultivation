# BUILD_PLAN.md

Work top to bottom. One task per AI session or prompt. After each task: run it, test it, commit with a clear message. Do not start the next task until the current one passes its "Done when" check.

**Before each task:** paste PROJECT.md, then paste the task text below.

---

## Phase 0: Setup (before any AI coding)
- [ ] Create GitHub repo, add `.gitignore` (Python, Node, `.env`), `README.md`
- [ ] Create Supabase project; save DB connection string and JWT secret in a local `.env`
- [ ] Place `PROJECT.md` and `BUILD_PLAN.md` in the repo root
- [ ] Sketch wireframes on paper for: home, listing detail, profile, forum thread, admin queue

**Done when:** repo is pushed and the spec files are committed.

---

## Phase 1: Backend foundation
**Task 1.1: Django project and Supabase connection**
Create `backend/` with Django, DRF, simplejwt, django-cors-headers, psycopg. Point `DATABASES` at Supabase Postgres via `.env`. Add apps: accounts, marketplace, forum, adminpanel.
*Done when:* `python manage.py migrate` succeeds and tables appear in Supabase.

**Task 1.2: Custom User and Profile**
Email-based custom User, Profile with approval_status, tier, can_sell, and stats fields. Auto-create Profile on user creation.
*Done when:* creating a user in Django admin creates a pending profile.

**Task 1.3: Auth endpoints**
Register, login (JWT), refresh, "me" endpoint returning user and profile.
*Done when:* all four work in Postman or curl and tests pass.

**Task 1.4: Approval flow**
Admin-only endpoints to list pending farmers, approve, and reject (with reason). Permission class `IsApproved` for later use.
*Done when:* a pending user is blocked from an approved-only test endpoint, and passes after approval.

---

## Phase 2: Forum (simplest feature, builds confidence)
**Task 2.1:** Tag, Post, Comment, Vote models and migrations
**Task 2.2:** Post CRUD API with tag filtering, type filter (question/article), pagination
**Task 2.3:** Comments (with replies) and upvote toggle
**Task 2.4:** Admin moderation: hide post or comment

*Done when:* an approved user can post, comment and upvote; a guest can only read; an admin can hide content.

---

## Phase 3: Marketplace
**Task 3.1:** Listing model and CRUD API (owner-only edit, approved-only create)
**Task 3.2:** Search and filters: keyword, category, location, price range
**Task 3.3:** Listing limit by tier (3 / 10 / unlimited), enforced in a service. Add the check inside assert_can_create_listing in marketplace/services.py; the view stays unchanged.
**Task 3.4:** Transaction model and state machine in `services.py`, with one function per transition and tests for every allowed and forbidden transition.Transaction.listing uses on_delete=PROTECT.
**Task 3.5:** Transaction endpoints: create, confirm, cancel, dispute, admin resolve
**Task 3.6:** Review model and endpoint, only on completed transactions, one per reviewer

*Done when:* two test users can run a full agreed, completed, reviewed cycle through the API, and every illegal transition returns 400.

---

## Phase 4: Reputation and tiers
**Task 4.1:** TierRule model, seeded with the thresholds from PROJECT.md
**Task 4.2:** Stats service: recalculate completed_transactions, avg_rating, articles_count
**Task 4.3:** Tier service: apply rules, update `Profile.tier`. Call from Django signals on transaction completed, review created, article published
**Task 4.4:** Public profile endpoint with stats and tier

*Done when:* completing 5 transactions with good ratings promotes a test user to Intermediate automatically.

---

## Phase 5: Frontend
**Task 5.1:** Vite + React setup, router, axios client with JWT handling, layout and nav
**Task 5.2:** Register, login, logout, protected routes, "pending approval" screen
**Task 5.3:** Marketplace pages: listing grid with search and filters, listing detail, create/edit form. Downscale photos in the browser (for example, max 1600 px JPEG) so uploads stay under 2 MB.
**Task 5.4:** Transaction UI: start, confirm, cancel, dispute, history list, review form
**Task 5.5:** Forum pages: list, thread, create post, comments, upvote
**Task 5.6:** Profile page: tier badge, stats, listings, posts, reviews
**Task 5.7:** Admin pages: approval queue, moderation list

*Done when:* the whole v1 flow from PROJECT.md section 1 works in the browser on a phone-sized screen.

---

## Phase 6: Harden and ship v1
- [ ] Run through the security checklist in PROJECT.md
- [ ] Write a `recount_upvotes` management command that recalculates `Post.upvotes` from the `Vote` rows (deleting a user deletes their votes but not the counter), and run it before launch
- [ ] Write a manual test script covering the main user journey
- [ ] Seed realistic demo data (farmers, listings, posts)
- [ ] Deploy: backend (Render or Railway), frontend (Vercel), env vars set
- [ ] Tag the commit `v1.0`

---

## Phase 7 (v2): Add only after v1 is stable
**7.1 Chat:** Supabase `messages` table, Django endpoint that issues the Supabase-signed JWT, RLS policies so users read only their own conversations, React chat UI with Realtime subscription
**7.2 Disputes:** admin dispute screens with notes and resolution history
**7.3 Analytics:** dashboard endpoint (users, listings, completed transactions per week) and charts
**7.4 Listing moderation:** moderator hide/unhide of listings with hidden_at, hidden_by and hidden_reason audit fields, mirroring the forum.

---

## Prompt template for each task
```
[Paste PROJECT.md]

Current task: <paste task text>

Before coding: restate the task, list the files you'll create or change, and
flag anything ambiguous. Then implement only this task, add tests, and tell
me how to verify it manually.
```

## Working habits
1. Commit after every passing task. If the AI breaks something, `git reset` instead of patching a mess.
2. Read every diff before accepting it. If you can't explain a piece of code, ask the AI to explain it. You'll need to defend it.
3. If a session gets long and confused, start a fresh one with PROJECT.md and the task.
4. Update PROJECT.md the moment a decision changes.

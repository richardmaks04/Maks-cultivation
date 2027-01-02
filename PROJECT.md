# PROJECT.md: Farming Platform (working title: Agri-Connect 2)

> Paste this file at the start of every AI coding session (or keep it in the repo root so tools like Claude Code and Cursor read it automatically). Update it whenever a decision changes. If code and this file disagree, ask me before choosing.

## 1. Purpose
A web platform for Nigerian farmers to trade goods, equipment and services, share knowledge, and build a visible reputation. It upgrades the earlier Agri-Connect capstone (a farming knowledge platform for smallholder farmers) by adding a marketplace, a community forum, admin verification, and reputation tiers.

**Primary users:** smallholder farmers, many on mobile phones with limited data. Keep pages light and the UI simple.

**"Done" for v1:** a verified farmer can register, get approved by an admin, post a listing, agree and complete a transaction with another user, leave a review, and post in the forum, with the profile and tier updating automatically.

## 2. Roles
| Role | Can do |
|---|---|
| Guest | Browse listings, read forum, view public profiles |
| Farmer (Novice, Intermediate, Expert) | After admin approval: create listings, start transactions, review, post and comment |
| Admin / Moderator | Approve or reject farmers, moderate content, resolve disputes, view analytics |

**Decision:** Vendor is NOT a separate role. Any approved user can sell goods, equipment or services. The listing `category` determines what it is.

## 3. Scope

### v1 (must have)
1. Auth, registration, profile
2. Admin approval queue for farmers
3. Marketplace: listings, search and filters
4. Transaction flow with state machine
5. Reviews tied to completed transactions
6. Forum: Q&A threads, articles, comments, tags, upvotes
7. Tiers and stats computed automatically

### v2 (only after v1 works end to end)
- Private 1:1 chat (Supabase Realtime)
- Dispute resolution screens
- Analytics dashboard
- Notifications, image optimisation, payments
- Moderator takedown of listings (hide with audit fields, like forum moderation)

**Out of scope entirely:** payment processing, delivery logistics, mobile app.

## 4. Tech stack (fixed, do not change without asking)
- **Backend:** Django + Django REST Framework
- **Frontend:** React (Vite), React Router, axios
- **Database:** Supabase-hosted Postgres, connected through Django's `DATABASES`
- **Realtime chat (v2):** Supabase Realtime on a `messages` table
- **Auth:** Django owns accounts (JWT via `djangorestframework-simplejwt`). Supabase does NOT own users.
- **Chat auth bridge (v2):** Django issues a short-lived JWT signed with the Supabase JWT secret, containing the Django user id, so Supabase RLS can identify the user.

## 5. Architecture rules
1. Django is the single source of truth for users, business logic and permissions.
2. All state changes (transactions, tiers, approvals) happen in Django services, never in the frontend.
3. Business logic lives in `services.py` per app, not in views or serializers.
4. Views stay thin: validate, call a service, return a response.
5. Chat messages are the only data written directly from the browser to Supabase.
6. Never add a dependency without asking first.

## 6. Folder structure
```
repo/
  PROJECT.md
  BUILD_PLAN.md
  backend/
    manage.py
    config/            # settings, urls
    accounts/          # User, Profile, approval, tiers, summaries.py (user_summary)
    marketplace/       # Listing, Transaction, Review
    forum/             # Post, Comment, Tag, Vote
    adminpanel/        # moderation and analytics endpoints
  frontend/
    src/
      api/             # axios client and endpoint functions
      components/
      pages/
      hooks/
```

## 7. Data model (summary)

**User**: Django's custom user model, email-based login.

**Profile** (one-to-one with User): `display_name`, `location` (state/LGA), `bio`, `phone`, `approval_status` (pending/approved/rejected), `tier` (novice/intermediate/expert), `can_sell` (bool), denormalized stats: `completed_transactions`, `avg_rating`, `articles_count`.

**Listing**: `owner` (FK, CASCADE), `title` (max 120), `description` (max 2,000), `category` (goods/equipment/service), `price` (Decimal 12,2, greater than 0, enforced by a CheckConstraint), `price_unit` (kg, tonne, bag, basket, bunch, crate, piece, litre, hour, day, job), `location` (free text, max 100), `image` (optional), `status` (active/sold/hidden), timestamps.


**Review**: `transaction` (one per reviewer per transaction), `reviewer`, `reviewee`, `rating` (1 to 5), `comment`. Only allowed when the transaction is completed. **Transaction**: `listing` (PROTECT), `buyer` and `seller` (PROTECT), `status` (agreed/completed/disputed/cancelled), `agreed_price` (total for the deal), `buyer_confirmed`, `seller_confirmed`, timestamps. Users with transaction history are deactivated, not deleted.

Review: `reviewer` and `reviewee` will also use PROTECT (Task 3.6).

**Post**: `author` (nullable, SET_NULL), `post_type` (question/article), `title`, `body`, `tags` (many-to-many), `upvotes` (stored counter), `is_hidden`, `hidden_at`, `hidden_by` (nullable, SET_NULL), `hidden_reason` (optional, max 200), timestamps. A CheckConstraint enforces: not hidden means `hidden_at`, `hidden_by` and `hidden_reason` are empty; hidden means `hidden_at` is set.

**Comment**: `post`, `author` (nullable, SET_NULL), `body`, `parent` (optional, for replies), `is_hidden` (default false), `hidden_at`, `hidden_by` (nullable, SET_NULL), `hidden_reason` (optional, max 200), timestamps. Same CheckConstraint as Post.

**Tag**: `name` (unique, lowercase, normalized by `Tag.normalize_name`). **Vote**: `user`, `post`, unique together; deleted with its user or post (CASCADE).

**TierRule**: `tier`, `min_completed_transactions`, `min_avg_rating`, `min_articles`. Editable in Django admin so thresholds are configurable.

**Message** (Supabase, v2): `id`, `sender_id`, `receiver_id`, `body`, `created_at`. Protected by RLS.

## 8. Business rules

### Transaction state machine
```
agreed -> completed   (both buyer and seller confirm)
agreed -> cancelled   (either party)
agreed -> disputed    (either party)
disputed -> completed (admin only)
disputed -> cancelled (admin only)
```
- Any other transition is rejected with a 400.
- Buyer cannot be the seller.
- Only approved users can start a transaction.
- Entering `completed` triggers a stats update for both users.
- Implement transitions in `marketplace/services.py` as one function per transition.

- The buyer starts a transaction and enters the total price. The seller has not consented at that point and can cancel.
- The buyer must be approved and the seller approved with `can_sell`. Another user's hidden listing returns 404, a sold one 409, your own 400.
- Goods allow one open (agreed or disputed) transaction per listing; equipment and services one per buyer. Blocked starts return 409.
- Escape hatch: the seller can cancel an agreed deal to free a goods listing. A disputed deal needs an admin.
- The second confirmation completes the deal. A repeat confirm returns 400.
- Completion marks goods `sold`; equipment and services stay `active`.
- Only staff or superusers who are not a party can resolve a dispute.
- A listing with any transaction cannot be deleted (409); hide it.

### Tiers (public, configurable)
| Tier | Completed transactions | Avg rating | Articles |
|---|---|---|---|
| Novice | default after approval | n/a | n/a |
| Intermediate | 5 | 4.0 | 0 |
| Expert | 20 | 4.3 | 3 |

Tiers are recalculated whenever a transaction completes, a review is added, or an article is published. Tier gates: Novice may have 3 active listings; Intermediate 10; Expert unlimited. Expert posts get an "Expert" badge.

### Approval
New accounts start `pending`. Pending users can browse and read only. Admin approves or rejects with an optional reason.

### Forum rules
- Deleting a user keeps their posts and comments (`author` becomes null; the UI shows "Deleted user"). Their votes are deleted.
- Read endpoints are open to everyone, including guests and pending or rejected users. Write endpoints require an approved user: guests get 401, pending and rejected users get 403.
- Tag names are normalized with `Tag.normalize_name()` everywhere, including in the API, never with ad hoc `.lower()` calls.
- A post has at most 5 tags. Each tag name is at most 30 characters (after trimming).
- `GET /api/posts/` supports `?type=question|article` and `?tag=<name>` (one tag, normalized). Pagination uses the global setting (20 per page). List items carry a 200-character excerpt; the detail endpoint carries the full body.
- Post list and detail also carry `comment_count` and `has_upvoted`. Both are queryset annotations (`Count` with a filter, and `Exists`), never per-row queries, and a test guards that the query count does not grow with the number of posts. `comment_count` counts only comments with `is_hidden=False` whose parent (if any) is also not hidden, so it matches what the comment list shows. `has_upvoted` is false for guests.
- `post_type` cannot change after creation.
- Only the author can edit or delete a post or a comment. Moderators and admins cannot edit other people's content, and a post's author cannot edit or delete other people's comments on it. Their tool is hide/unhide (Task 2.4).
- Delete rule for posts: an author may permanently delete their own post only if no other user has commented on it. The author's own comments do not count. Comments from deleted users and hidden comments from other users do count. Otherwise the API returns 409 with a clear `{"detail": ...}` message. Editing stays allowed. Deleting a post deletes its comments and votes.
- Comments: `GET /api/posts/{id}/comments/` returns the post's top-level comments (global pagination, oldest first), each with its replies embedded (oldest first, not paginated). `POST /api/posts/{id}/comments/` adds a comment, or a reply when `parent` is given. `PATCH` and `DELETE /api/comments/{id}/` edit and delete.
- Replies are one level deep. `parent` must be a visible, top-level comment on the same post; otherwise 400. Replying to a reply returns 400 with its own message.
- Comment bodies are trimmed, cannot be blank, and are at most 2,000 characters. Only the body can be edited; `post`, `parent` and `author` sent in an edit are ignored. `PUT` is not allowed.
- Delete rule for comments: an author may delete their own comment only if no other user has replied to it. The author's own replies do not count. Replies from deleted users and hidden replies from other users do count. Otherwise the API returns 409. Deleting a comment deletes its replies.
- Upvotes: `POST /api/posts/{id}/upvote/` toggles the current user's upvote and returns `{"upvoted": bool, "upvotes": int}`. The service in `forum/services.py` runs in `transaction.atomic()`, locks the post row, creates or deletes the `Vote`, and changes `Post.upvotes` with `F()` expressions. Users cannot upvote their own posts (400). Only approved users can upvote.
- Known counter drift: deleting a user deletes their votes but does not decrement `Post.upvotes`, so the counter can end up higher than the number of `Vote` rows. This is accepted for now. A `recount_upvotes` management command (Phase 6 in BUILD_PLAN.md) will recalculate the counter from the `Vote` rows.
- Hidden posts and comments are excluded from every public endpoint. A hidden post's detail, comments and upvote return 404 for everyone, including moderators and the author. Likewise, a hidden comment, a reply under a hidden parent, and any comment on a hidden post return 404 on edit and delete. Moderators see hidden content only through the moderation endpoints below.
- Moderation (`adminpanel`, permission `IsModerator`: `is_staff` or `is_superuser`): `POST /api/admin/posts/{id}/hide/` and `/unhide/`, the same for `comments`, and `GET /api/admin/hidden-posts/` and `/api/admin/hidden-comments/`. The lists show hidden items only, most recently hidden first, paginated, with the full body, the audit fields and the hider's `{id, display_name, tier}`. A hidden comment also carries its post's id and title. Hide accepts an optional `reason` (trimmed, at most 200 characters). Moderators may hide any content, including their own, but still cannot edit or delete other people's content.
- Hide and unhide are conditional updates in `forum/services.py` (filter on the current state, check the rows changed), so two moderators acting at once cannot overwrite each other's audit fields. Hiding something already hidden, or unhiding something not hidden, returns 409. Hiding does not change `updated_at`.
- Audit fields: `hidden_at`, `hidden_by` (set to null if that user is deleted) and `hidden_reason`. Unhiding clears them. Past hides are not kept; a history log is v2 alongside dispute screens.
- Hiding changes nothing else: upvotes, votes, comments and counters stay as they were, and unhiding restores everything. `comment_count` drops while a comment is hidden (and for replies under a hidden parent) and returns after unhide. Authors get no notification; notifications are v2.
- In Django admin, `is_hidden` and the audit fields are read-only. Use the "Hide selected" and "Unhide selected" actions, which call the same services (no reason can be entered there).
- Hidden articles do not count toward `articles_count` (to be implemented in Task 4.2).
- API author info is `{id, display_name, tier}` only. A deleted author appears as `{id: null, display_name: "Deleted user", tier: null}`, and a blank display name appears as "Farmer".Implemented once in accounts/summaries.user_summary; forum's author_summary is a thin wrapper.

### Marketplace rules (Task 3.1)
- `GET /api/listings/` and `GET /api/listings/{id}/` are open to everyone, including guests and pending or rejected users. The list shows `active` listings only. Detail shows `active` and `sold` listings. A `hidden` listing returns 404 for everyone except its owner.
- `GET /api/listings/mine/` (any signed-in user) returns the caller's own listings in every status, paginated, newest first.
- `POST /api/listings/` requires an approved user whose `profile.can_sell` is true. Otherwise: guests 401, pending or rejected 403, `can_sell` false 403 with a clear message. `create_listing` calls `assert_can_create_listing`, where Task 3.3 adds the tier limit.
- `PATCH` and `DELETE /api/listings/{id}/` are for the owner only, who must still be approved. `PUT` is not allowed. Another user's visible listing returns 403, and another user's hidden listing returns 404.
- The owner can set `status` to `active` or `hidden` only. `sold` is set by the transaction flow (Task 3.4), and a sold listing's status cannot be changed by the owner.
- Title and description are trimmed and cannot be blank. The `owner` and `id` fields in a request body are ignored.
- Images: JPEG, PNG or WebP, at most 2 MB and 25 megapixels. Each is re-encoded by `process_listing_image` (EXIF/metadata stripped, orientation applied) and stored under a random UUID filename. Replacing an image is supported. Removing one without deleting the listing is not. Old files are deleted via `transaction.on_commit` after replace or delete. Files live in local `MEDIA_ROOT` for now. Task 5.3 must downscale photos in the browser before upload.
- Listing responses carry `owner` as `{id, display_name, tier}`, built by `accounts.summaries.user_summary`. Forum's `author_summary` wraps the same function.
- Updates use `save(update_fields=...)` so a stale save cannot overwrite a status changed by a transaction.
- `GET /api/listings/` accepts `q`, `category`, `location`, `min_price` and `max_price`, combined with AND. Blank values and unknown parameters are ignored. Every word in `q` (max 100 characters) must appear in the title or description. `location` is a partial match; both are case-insensitive. Prices are inclusive, compare the raw price (ignoring `price_unit`) and follow the digit limits of `Listing.price`. Invalid input returns 400. `mine/` is not filtered.
- Tier limits count `active` listings only: Novice 3, Intermediate 10, Expert unlimited. Creating an active listing or reactivating a hidden one over the limit returns 409. Hidden listings can always be created (subject to `can_sell`). Owners already over the limit keep their listings and can edit them. Django admin is not limited.

## 9. API conventions
- REST under `/api/`, JSON only, plural nouns: `/api/listings/`, `/api/transactions/`, `/api/posts/`.
- Pagination on every list endpoint (20 per page).
- Permissions via DRF permission classes, never ad hoc checks in views.
- Consistent error shape: `{"detail": "message"}`.
- Actions on a resource use `POST /api/transactions/{id}/confirm/`, `/cancel/`, `/dispute/`.
- Use 409 for a valid request that current state blocks (for example, deleting a post other users have commented on).
- Endpoints that accept an image use multipart/form-data; all others use JSON.
- List filters are query parameters; invalid values return 400 `{"detail": "..."}`.
- Exception to the 409 rule: illegal transaction transitions, including a repeat confirm, return 400.

## 10. Coding conventions
- Python: PEP 8, type hints on services, docstrings on public functions.
- Models: `snake_case` fields, `TextChoices` for enums.
- React: function components and hooks, one component per file, API calls only in `src/api/`.
- Env vars only through `.env`; never commit secrets. `.env.example` lists the keys.
- Every new endpoint gets at least one test for the happy path and one for a permission failure.

## 11. Security checklist
- `.env` and `db.sqlite3` in `.gitignore` from the first commit
- CORS restricted to the frontend origin
- Validate and limit image upload size and type
- Rate-limit login and registration
- Passwords handled only by Django's hashers
- Supabase service key never in the frontend

## 12. Rules for the AI assistant
1. Work on ONE task at a time from BUILD_PLAN.md. Do not build ahead.
2. Before writing code, restate the task and list the files you will change.
3. Do not touch files outside the task without asking.
4. Do not change the stack, rename models, or alter this spec silently.
5. After each task, tell me how to test it manually.
6. If something is ambiguous, ask instead of guessing.

# apps/accounts/AGENTS.md — Authentication

Read `apps/AGENTS.md` first.

- Owns login/logout and the user-facing auth surface. Uses Django's auth
  framework; do not roll custom password/session handling.
- Owns `Organization` and `Membership`. Membership records the organization,
  user, role, lifecycle status, inviter, and join time.
- A staff user (`is_staff=True`) remains the platform administrator. Active
  organization owners/managers gain company-farm visibility through the
  centralized policy in `apps/core/access.py`; other roles require explicit
  farm assignment until finer permissions are implemented.
- Collect only necessary personal data (Philippine Data Privacy Act); see
  `apps/AGENTS.md` §5.

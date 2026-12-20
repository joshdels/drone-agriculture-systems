# apps/accounts/AGENTS.md — Authentication

Read `apps/AGENTS.md` first.

- Owns login/logout and the user-facing auth surface. Uses Django's auth
  framework; do not roll custom password/session handling.
- Owns `Organization` and `Membership`. Membership records the organization,
  user, role, lifecycle status, inviter, and join time.
- A staff user (`is_staff=True`) remains the platform administrator. Every
  active organization membership gains read-only company-farm and published
  result visibility through the centralized policy in `apps/core/access.py`.
  Company clients share the Django login with staff but are routed to the
  client portal; Django staff remains the only write-capable role in this
  phase.
- Collect only necessary personal data (Philippine Data Privacy Act); see
  `apps/AGENTS.md` §5.

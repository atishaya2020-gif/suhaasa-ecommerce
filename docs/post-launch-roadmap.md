# Post-Launch Roadmap & Deferred Features

## Deferred: Secure Guest Order Retrieval

### Reason
No outbound email infrastructure or email verification mechanism currently exists in the codebase. Exposing order lookup strictly by order number introduces severe security and privacy risks (order enumeration and data leaks).

### Required Implementation Plan
1. Integrate a transactional email provider (e.g., SendGrid, Postmark, or AWS SES).
2. Implement time-limited, single-use magic links or OTP verification codes sent via email upon guest lookup requests.
3. Add strict rate limiting and brute-force protection to lookup endpoints.
4. Implement privacy-safe confirmation checks before returning order payload items or payment statuses.
5. Add comprehensive unit and integration test coverage for guest lookup workflows.

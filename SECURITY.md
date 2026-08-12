# Security Policy

## Reporting Vulnerabilities

If you discover a security vulnerability, please report it responsibly:

- **Do NOT** open a public GitHub issue
- Email the maintainer directly (see README for contact)
- Include: description, steps to reproduce, potential impact

## Security Measures

### Authentication
- Passwords hashed with werkzeug (pbkdf2)
- Session-based auth with HttpOnly, SameSite=Lax cookies
- 8-hour session lifetime with server-side expiry enforcement
- CSRF protection via HMAC-compared tokens

### Authorization
- Role-based: regular user vs admin
- Admin auto-repair on login (prevents accidental lockout)
- Last-admin protection (cannot delete the final admin)

### Input Validation
- All SQL queries use parameterized statements (psycopg2 `%s`)
- Form validation via frozen dataclasses with whitelist checks
- Text field length limits enforced in `validate_text_length()`
- SQL identifiers validated against `[a-zA-Z_][a-zA-Z0-9_]*` regex

### Rate Limiting
- Login: 10/minute, 30/hour
- API endpoints: 30/minute
- Admin operations: 30/minute
- Redis-backed in production

### Headers
- Content-Security-Policy with nonce-based script allowlisting
- X-Frame-Options: DENY
- X-Content-Type-Options: nosniff
- Referrer-Policy: strict-origin-when-cross-origin
- Permissions-Policy: restricts camera, microphone, geolocation

### Infrastructure
- Non-root Docker user (uid 1000)
- SSL/TLS in production (configurable)
- Environment variables for all secrets (no hardcoded credentials)

## Known Limitations

- No MFA/2FA support
- No password complexity requirements beyond length >= 8
- No audit log rotation
- No account lockout after failed attempts

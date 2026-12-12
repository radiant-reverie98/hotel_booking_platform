# CheckInn — AI Hotel Booking Platform

React + Vite frontend scaffold.

## Development

```sh
cd client
npm ci
npm run dev
```

Run `npm run build` to compile production assets.

The original CheckInn design will be implemented in upcoming development.

## Clerk authentication

Copy `client/.env.example` to `client/.env.local` and set
`VITE_CLERK_PUBLISHABLE_KEY` to your Clerk application's publishable key.
Restart Vite after changing it. Never put a Clerk secret key in a Vite environment variable.

In the Clerk dashboard, enable passwordless email verification codes, phone verification codes (if offering SMS), and Google as a social connection. Configure the required sign-up fields to match the form: first name, last name and one identifier. The app uses `/login`, `/register`, and `/sso-callback`. Successful authentication returns to the landing page.

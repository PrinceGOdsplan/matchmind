# Admin and the public surface

The landing page and the matches panel are public. The admin area is not. It has its own login page, it is marked noindex, and no public page links to it.

A password form is an easy thing to hammer, so failed logins are limited: five from one visitor, or twenty in total, in 15 minutes. Ticket generation and related write routes use the same admin session. Logged-out callers get a redirect or 401, not the tool.

A rate-limit rule on the MatchMind host sits in front of the site as well. I did not turn on a broader bot fight mode for the rest of the domain.

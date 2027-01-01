# Cluck Discovery — public repository browsing

Discovery opens offline. Search sends only explicitly entered keywords and the
selected filters to the GitHub public repository-search endpoint using the
existing TLS-validated, bounded GitHub metadata transport. No credentials,
file uploads, query history, profile tracking or automatic refresh. GitHub sees
the query and normal connection metadata; do not enter private information.
One page (25 or 10), one request per click, no automatic retry. Rate limits and
partial results are disclosed. Cancel discards the result; a blocking network
read can take until the existing HTTPS timeout.

Category colors label the search topics or matching supplied topics, not trust.
Some projects omit topics or use different topics and will not be found. Top 10
is the first page by GitHub star count for the selected keywords/category;
Recently updated uses GitHub's updated sort, while the displayed Last push is
its separate pushed_at field. Hidden eggs uses 0–499 stars and a push within the
past 365 days. Neither activity nor popularity implies quality or safety.
Forks can appear, older archived repositories can be included explicitly. The
license is a reported SPDX identifier, not a rights review. Discovery does not
fetch release details, evaluate file safety or inspect source.

Near-name hints use a deliberately simple normalization of repository names
within the returned page; the full owner/repository remains visible. This is
not a global impersonation detector and does not establish a trusted publisher.

Open project on GitHub opens only the canonical owner/repository URL in the default browser after an explicit click. It does not open metadata-supplied links, retrieve the page, log in or star anything. Browser networking and history follow the browser's own settings.

Prepare Fetch/Prepare subscription prefill only a validated canonical repository
URL. Explicitly find the release to check checksums or open/select a Watchlist
and click Subscribe. No implicit downloads, subscriptions, or baseline changes.

Official references:
- https://docs.github.com/en/rest/search/search#search-repositories
- https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories

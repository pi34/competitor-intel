"""
GitHub activity scraper for competitor intelligence.
Set GITHUB_TOKEN env var for 5000 req/hr (vs 60 unauthenticated).
"""

import os
import requests
import json
from datetime import datetime, timezone

TOKEN = os.environ.get("GITHUB_TOKEN", "")

HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "competitor-intel-monitor/0.1",
    **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
}

COMPETITORS = {
    "stripe": "stripe",
    "linear": "linear",
    "vercel": "vercel",
}


def check_rate_limit() -> dict:
    r = requests.get("https://api.github.com/rate_limit", headers=HEADERS, timeout=10)
    r.raise_for_status()
    core = r.json()["resources"]["core"]
    return {"remaining": core["remaining"], "limit": core["limit"], "reset": core["reset"]}


def fetch_recent_repos(org: str, limit: int = 10) -> list[dict]:
    url = f"https://api.github.com/orgs/{org}/repos"
    r = requests.get(url, headers=HEADERS, params={"sort": "pushed", "per_page": limit, "type": "public"}, timeout=10)
    r.raise_for_status()
    return [
        {
            "name": repo["name"],
            "description": repo["description"],
            "stars": repo["stargazers_count"],
            "forks": repo["forks_count"],
            "language": repo["language"],
            "last_pushed": repo["pushed_at"],
            "open_issues": repo["open_issues_count"],
            "url": repo["html_url"],
            "topics": repo.get("topics", []),
        }
        for repo in r.json()
    ]


def fetch_recent_releases(org: str, repo: str, limit: int = 3) -> list[dict]:
    url = f"https://api.github.com/repos/{org}/{repo}/releases"
    r = requests.get(url, headers=HEADERS, params={"per_page": limit}, timeout=10)
    if r.status_code in (404, 403):
        return []
    r.raise_for_status()
    return [
        {
            "tag": rel["tag_name"],
            "name": rel["name"],
            "published_at": rel["published_at"],
            "prerelease": rel["prerelease"],
            "body_snippet": (rel.get("body") or "")[:400],
        }
        for rel in r.json()
    ]


def fetch_org_events(org: str, limit: int = 30) -> list[dict]:
    url = f"https://api.github.com/orgs/{org}/events"
    r = requests.get(url, headers=HEADERS, params={"per_page": limit}, timeout=10)
    if r.status_code in (404, 403):
        return []
    r.raise_for_status()
    summary: dict[str, int] = {}
    for ev in r.json():
        summary[ev["type"]] = summary.get(ev["type"], 0) + 1
    return [{"event_type": k, "count": v} for k, v in sorted(summary.items(), key=lambda x: -x[1])]


def scrape_competitor(name: str, org: str) -> dict:
    print(f"\n--- {name.upper()} ({org}) ---")

    repos = fetch_recent_repos(org)
    print(f"  Repos: {[r['name'] for r in repos]}")

    # Only fetch releases for top 2 repos to conserve API calls
    releases: dict[str, list] = {}
    for repo in repos[:2]:
        rels = fetch_recent_releases(org, repo["name"])
        if rels:
            releases[repo["name"]] = rels
            print(f"  Releases for {repo['name']}: {[r['tag'] for r in rels]}")

    events = fetch_org_events(org)
    print(f"  Events: {events[:4]}")

    return {
        "competitor": name,
        "org": org,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "recent_repos": repos,
        "recent_releases": releases,
        "event_summary": events,
    }


def print_summary(results: dict):
    for name, data in results.items():
        if "error" in data:
            print(f"\n=== {name.upper()} — ERROR: {data['error']} ===")
            continue

        print(f"\n=== {name.upper()} ===")
        print(f"  Most recently active repos:")
        for r in data["recent_repos"][:5]:
            pushed = r["last_pushed"][:10]
            lang = (r["language"] or "").ljust(12)
            print(f"    {r['name']:45s} pushed={pushed}  stars={r['stars']:>6}  {lang}")

        if data["recent_releases"]:
            print(f"  Recent releases:")
            for repo_name, rels in data["recent_releases"].items():
                for rel in rels[:2]:
                    print(f"    [{repo_name}] {rel['tag']} — {rel['published_at'][:10]}")
                    if rel["body_snippet"]:
                        snippet = rel["body_snippet"].replace("\n", " ")[:140]
                        print(f"      > {snippet}")

        if data["event_summary"]:
            print(f"  GitHub event types (last 30):")
            for ev in data["event_summary"][:5]:
                print(f"    {ev['event_type']:35s} x{ev['count']}")


def main():
    rl = check_rate_limit()
    print(f"GitHub rate limit: {rl['remaining']}/{rl['limit']} remaining")
    if not TOKEN:
        print("  Tip: set GITHUB_TOKEN env var to raise limit to 5000/hr")

    if rl["remaining"] < 20:
        print(f"  WARNING: only {rl['remaining']} requests left — results may be incomplete")

    results = {}
    for name, org in COMPETITORS.items():
        try:
            results[name] = scrape_competitor(name, org)
        except Exception as e:
            print(f"  ERROR scraping {name}: {e}")
            results[name] = {"competitor": name, "error": str(e)}

    with open("github_raw.json", "w") as f:
        json.dump(results, f, indent=2)
    print("\n\nRaw JSON → github_raw.json")

    print_summary(results)


if __name__ == "__main__":
    main()

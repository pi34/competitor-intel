"""
Claude-powered strategic signal analysis for competitor GitHub data.
"""

import json
import os
import anthropic

SYSTEM_PROMPT = """You are a senior competitive intelligence analyst embedded at a B2B SaaS startup.
Your job is NOT to summarize what competitors are doing. Your job is to interpret what their
GitHub activity means strategically — what it signals about their roadmap, priorities, and
potential threats to us.

You think like a founder who needs to make product and GTM decisions based on this intelligence.

When you analyze competitor data:
- Lead with the most dangerous insight first
- Be specific about the threat level and timeline
- Call out if they're moving into territory that could hurt us
- Identify what they're NOT doing (gaps we can exploit)
- Flag any stealth moves hidden in boring-sounding repo names or release notes
- Give a "worry score" 1-10 for each competitor (10 = existential threat moving fast)

Do not hedge. Do not say "it appears" or "this might suggest." Make a call."""


def build_analysis_prompt(competitor_data: dict) -> str:
    name = competitor_data["competitor"].upper()
    scraped_at = competitor_data.get("scraped_at", "unknown")

    repos = competitor_data.get("recent_repos", [])
    releases = competitor_data.get("recent_releases", {})
    events = competitor_data.get("event_summary", [])

    repo_lines = []
    for r in repos[:8]:
        topics = f"  topics={r['topics']}" if r.get("topics") else ""
        repo_lines.append(
            f"  - {r['name']} | stars={r['stars']} | lang={r['language']} | "
            f"pushed={r['last_pushed'][:10]} | issues={r['open_issues']}{topics}"
        )
        if r.get("description"):
            repo_lines.append(f"    desc: {r['description']}")

    release_lines = []
    for repo_name, rels in releases.items():
        for rel in rels:
            release_lines.append(f"  - [{repo_name}] {rel['tag']} — {rel['published_at'][:10]}")
            if rel.get("body_snippet"):
                snippet = rel["body_snippet"].replace("\n", " ")[:300]
                release_lines.append(f"    notes: {snippet}")

    event_lines = [f"  - {e['event_type']}: {e['count']}" for e in events[:6]]

    return f"""Analyze {name}'s GitHub activity as of {scraped_at[:10]}.

RECENTLY ACTIVE REPOS:
{chr(10).join(repo_lines) if repo_lines else "  (none)"}

RECENT RELEASES:
{chr(10).join(release_lines) if release_lines else "  (none found)"}

GITHUB EVENT ACTIVITY (last 30 events):
{chr(10).join(event_lines) if event_lines else "  (none)"}

Provide your strategic analysis in this exact format:

## {name} — Strategic Signal

**Worry Score: X/10**

**What they're prioritizing right now:**
[2-3 bullet points, specific]

**The threat:**
[1-2 paragraphs. What does this mean for a startup competing with them? What's the specific danger?]

**What they're NOT doing (our window):**
[1-2 bullet points of gaps or slowdowns]

**Watch closely:**
[1 specific thing to monitor in the next 30-60 days]
"""


def analyze_competitor(client: anthropic.Anthropic, competitor_data: dict) -> str:
    name = competitor_data["competitor"]
    print(f"  Analyzing {name}...", end="", flush=True)

    prompt = build_analysis_prompt(competitor_data)

    with client.messages.stream(
        model="claude-opus-4-7",
        max_tokens=1024,
        thinking={"type": "adaptive"},
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        message = stream.get_final_message()

    text_blocks = [b.text for b in message.content if b.type == "text"]
    result = "\n".join(text_blocks)

    usage = message.usage
    cache_read = getattr(usage, "cache_read_input_tokens", 0)
    print(f" done (tokens: {usage.input_tokens} in / {usage.output_tokens} out | cache_read={cache_read})")

    return result


def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_KEY")
    if not api_key:
        print("ERROR: set ANTHROPIC_API_KEY or ANTHROPIC_KEY")
        return

    raw_path = "github_raw.json"
    if not os.path.exists(raw_path):
        print(f"ERROR: {raw_path} not found — run github_scraper.py first")
        return

    with open(raw_path) as f:
        raw_data = json.load(f)

    client = anthropic.Anthropic(api_key=api_key)

    print("Running Claude analysis...\n")
    signals = {}

    for name, data in raw_data.items():
        if "error" in data:
            print(f"  Skipping {name} (scrape error: {data['error'][:60]})")
            continue
        try:
            signals[name] = analyze_competitor(client, data)
        except Exception as e:
            print(f"\n  ERROR analyzing {name}: {e}")
            signals[name] = f"Analysis failed: {e}"

    # Save full output
    output_path = "signals.json"
    with open(output_path, "w") as f:
        json.dump(signals, f, indent=2)
    print(f"\nSignals saved → {output_path}")

    # Print to terminal
    print("\n" + "=" * 70)
    print("COMPETITIVE INTELLIGENCE SIGNALS")
    print("=" * 70)
    for name, signal in signals.items():
        print(f"\n{signal}")
        print("\n" + "-" * 70)


if __name__ == "__main__":
    main()

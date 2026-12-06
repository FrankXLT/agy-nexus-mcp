# Overview

**AGY-Nexus MCP** (`v5.0.0`) is a lease-gated remote observation gallery and bounded coordinator connecting **Google Gemini**, **Overwatch Studio**, and your local **Antigravity IDE**. Instead of leaving workstation runs unobserved or exposing interactive shells to the public internet, it gives you a calm window into delta-sliced session updates, git diffs, pinned visual captures, and live quota headroom from any browser or mobile device while local execution remains sealed inside your private network.

## Why Workstation Coding Needs a Calm Remote Control

Stepping away from a coding workstation during multi-minute builds, test runs, or agent loops usually forces a poor compromise. Leaving an IDE running unsupervised means flying blind with no way to notice stalled loops, off-track edits, or silent exhaustion of weekly reasoning capacity, whereas opening interactive SSH tunnels or remote shell gateways to the internet exposes a private development machine to unnecessary risk.

Even when sitting right at the desk, an overgrown chat window degrades over the life of a feature. When one conversation explores unfamiliar files, edits code, runs checks, and reviews its own diffs inside a bloated prompt, context drift compounds and weekly pools drain early. **Delta Read-In Slices** (`last_seen_step` and `git_tree_hash` with a 64-line Unicode terminal sanitizer) and the **Compact Handoff Inbox** (`< 4 KB` headers until claimed) keep kickoffs and remote check-ins lean so both human attention and model capacity stay steady.

## How the Observation Gallery Works

In daily use, **AGY-Nexus MCP** ties four pieces together into a quiet workflow without ever handing a remote client an interactive shell. From a phone or web browser, **Google Gemini** connects through `/mcp` to read compact symbol and delta slices, inspect diffs, post `@gemini` requests, and stage scoped handoffs. Alongside that conversation, **Overwatch Studio** (`/web`) delivers a clean two-tab **`Analytics`** and **`Workspaces`** experience.

The **`Analytics` Tab** displays live `5h` and `7d` quota headroom, the **`Use in IDE`** recommendation card with its clickable **Launch Card** popover, and capacity-aware additive USD tier billing (**`Plan + Credits + API = Grand Total`**) paired with **`Display & Locale`** formatting preferences in Settings. Meanwhile, the **`Workspaces` Tab** unifies sessions, plans, cross-project **Project Notes**, `@gemini` requests, and handoff history beside batch image uploads and capture galleries with one-tap **Optional-Text Image Pins** (`#1`, `#2`, `#3`).

Underneath both views, the **`:8098` Host Companion** polls Antigravity Language Server quota telemetry every `60s`, inspects git/worktree state, and executes bounded **Background API Runs** on the metered **Gemini API Budget** at `0%` IDE pool cost.

## Four Design Principles & Guide Map

Four design principles keep this remote observation gallery predictable and secure. First, **Two Doorways** isolate remote traffic from private IDE control: external **Google Gemini** clients use the scoped `/mcp` Nexus bridge, whereas the local **Praxis IDE** doorway accepts only loopback or private-network requests and rejects reverse-proxy headers, browser origins, and public hosts. Second, **Per-Chat `1:1:1` Leases and Passkeys** replace shared passwords with per-conversation `nxl_` tokens bound to one chat, one repository, and one active lane, approved via a 4-character match code in **Overwatch Studio** alongside WebAuthn Passkeys and optional approved-IP recovery.

Third, **Live `5h` and `7d` Quota Headroom, Additive USD Billing & API Offload** pairs 60-second **Host Companion** polling across **Gemini IDE Pool**, **Partner IDE Pool**, and synced **Gemini API Budget** with the **`Use in IDE`** recommendation card, `Plan + Credits + API = Grand Total` USD cost modeling, and **Background API Runs** so interactive **Carbon 4**, **Neon 4**, **Hydrogen 4**, **Claude Opus**, and **Claude Sonnet** slots stay open. Fourth, **Bounded Waves & Delta Hygiene** pair `1:1:1` branch/worktree discipline with Delta Read-In Slices, Compact Handoff Inbox claims, and Clean-Seam Rollover cues.

Continue in **Why & First Run** with [02 · Use Cases & Core Concepts](CONCEPTS.md) to explore everyday scenarios and v5.0.0 terminology, then follow [03 · Quickstart & IDE Setup](QUICKSTART.md) to launch the server and pair your first lease before diving into **Workflows**, **Architecture**, and **Reference**.

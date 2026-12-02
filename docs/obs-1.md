# Card · Harbor is slow since this morning's release

Five requirements and two tickets, all worked live in Netra. Each one says what has to be true, not how: work it out
with your group, Netra, and your coding agent (Claude Code or Cursor, with the Netra MCP server connected and this repo
open in the same window). Your topic lead has the answers.

## Before you start

```
uv run python -m launchkit.check_setup --netra   # key, endpoint, one span reaching your group's project, the MCP server
uv run launchkit ui                              # the chat page
```

Maya's question, sent as Maya at Harbor, word for word:

> What is Stanley doing for its bottle launch this season? I want their message, their channels, and what we should avoid copying.

## Requirement 1 · Make the request explainable

Support must be able to find any customer's request and see what each search found. Make LaunchKit's traces do that,
then send Maya's question again.

**Done when**
- In Netra, you can filter the traces down to your own request by user and brand.
- Every `search_web` span in it shows `search.pages_found`.
- `uv run launchkit check obs-enrich` passes.

## Requirement 2 · Who else is affected?

Harbor says LaunchKit is slow since the release. Is it only Harbor? Use your group's dashboard (production only).

**Done when** you can say which brands changed at the release and by how much (the research step's time, searches per
request), and which did not.

## Requirement 3 · Find the cause

Why are Harbor's searches empty since v4? Ask your coding agent, through the Netra MCP server, with the repo open.

**Done when** you can name the line in the repo that causes it, and why it hits Harbor and not the other brands.

## Requirement 4 · Make it fail well

The cause will take time to fix. Until then, Maya should not wait a minute for an answer that hides a broken tool.
Design a guard as a group, then switch on the one LaunchKit has, send Maya's question again, and compare the two runs.

**Done when**
- Maya gets an honest answer, sooner.
- The trace shows that the guard fired and how many searches ran.
- You can show the difference between your run without the guard and your run with it.

## Requirement 5 · Know before Maya does (discussion)

No alert told anyone before Maya did.

**Done when** your group has chosen the signal and the threshold that would have warned you, and what would still tell
you the tool is broken once the guard hides the slowness.

## Ticket 1 · The wrong tool (session `seeded-1`)

> "I asked for the Flask Trail 750's warranty and got two years, 'from what the web says'. Our warranty is five years."

**Done when** you can point to the span that gives it away, say why the agent did this, and say what would fix it.

## Ticket 2 · The missing step (session `seeded-3`)

> "Maya told LaunchKit 'Remember: Maya prefers navy.' Support can't see whether it was saved: the trace stops at the turn."

**Done when** you can find the step that is missing from the trace, say why it is not there, and say what would fix it.

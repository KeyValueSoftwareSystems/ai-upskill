# Card · Harbor is slow since the v4 release

Five requirements and two tickets, worked live in Netra. Each one says what has to be true, not how: the group works
it out together. Your topic lead has the answers.

**Your topic lead drives.** The lead works in the Netra UI on the shared screen; the group reasons together and tells
the lead where to look.

- **Members have no Netra UI access.** To look at traces yourself (your own request in requirement 1, or to check a
  point), ask your coding agent through the Netra MCP server, with this repo open in the same window. **Claude Code is
  recommended**: every question here was tested in it. Cursor is untested for large traces.
- **If Claude Code asks to read a saved tool result, allow it.** A whole trace is too large to show inline, so Claude
  Code saves it to a file and reads it from there.
- **Time range: Past 30 days**, in the UI and in every question to the agent. Not "Last month".
- An agent question takes 30 to 75 seconds. Ask one clear question at a time.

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

**Done when** you can show, in Netra (through your agent, or on the lead's screen):
- your request, found by filtering on user and brand alone;
- each of its `search_web` spans, with the attribute `search.pages_found` and its value;

and `uv run launchkit check obs-enrich` passes.

## Requirement 2 · Who else is affected?

Harbor says LaunchKit is slow since the release. Is it only Harbor? Production only.

**Done when** you can show the numbers before and after v4, for Harbor, Ember and Alder: the research step's time and
the searches per request. Say which brands changed and which did not.

## Requirement 3 · Find the cause

Why are Harbor's searches empty since v4? Use the traces and the repo.

**Done when** you can show the trace evidence (what Harbor's searches return on v4, against another brand's) and the
line in the repo that causes it, and explain why it hits Harbor only.

## Requirement 4 · Make it fail well

The cause will take time to fix. Until then, Maya should not wait a minute for an answer that hides a broken tool.
Design a guard as a group, then switch on the one LaunchKit has, send Maya's question again, and compare the two runs.

**Done when** you can show your run without the guard next to your run with it: the number of searches, the total time,
the span where the guard stopped, and the attributes on the `turn` span that prove it fired. Maya's reply is honest.

## Requirement 5 · Know before Maya does (discussion)

No alert told anyone before Maya did.

**Done when** your group has chosen a signal and a threshold, and can show the numbers from Netra that say it would have
fired after the release and stayed quiet before it. Then: what still tells you the tool is broken once the guard hides
the slowness?

## Ticket 1 · The wrong tool (session `seeded-1`)

> "I asked for the Flask Trail 750's warranty and got two years, 'from what the web says'. Our warranty is five years."

**Done when** you can show the span and the attributes that prove why the agent did this, and say what would fix it.

## Ticket 2 · The missing step (session `seeded-3`)

> "Maya told LaunchKit 'Remember: Maya prefers navy.' Support can't see whether it was saved: the trace stops at the turn."

**Done when** you can show where the memory write went (the span, and what it is missing), explain why it is not in the
turn's trace, and say what would fix it.

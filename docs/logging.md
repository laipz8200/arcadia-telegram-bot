# Logging in the link correction bounded context

## Reading a log

These example entries show a short link timing out and the bot replying with
the other corrected link in the same group message.

```text
2027-01-01T10:00:03.002Z WARNING adapters.bilibili Short link lookup failed event=lookup_failed update_id=1042 resolver=bilibili error=ReadTimeout duration_ms=3002
2027-01-01T10:00:03.072Z INFO adapters.telegram Delivered links event=delivery update_id=1042 action=reply scope=group links=2 replies_sent=1 targets=1 duration_ms=3072
```

`links` counts all link occurrences, including repeats and links that need no
change. For a reply, `targets` counts distinct links sent and `replies_sent`
counts messages Telegram accepted. For an edit, `replacements` counts changed
occurrences. Delivery time includes authorization, resolution and Telegram calls.

Use `LOG_LEVEL` to choose the minimum severity. The default is `INFO`.
See [local startup](../README.md#follow-a-message-through-the-logs) and
[systemd setup](../deploy/README.md#after-setup).

| Level | Events and fields to look for |
| --- | --- |
| `DEBUG` | `skipped` explains why a handled message needed no action. `resolution` reports match counts. `lookup` distinguishes a cache hit, a video redirect and a non-video redirect. |
| `INFO` | `polling_starting` and `polling_stopped` mark the polling lifecycle. `connection_updated` records whether edits are allowed. `delivery` reports a confirmed reply, text edit or caption edit. |
| `WARNING` | `lookup_failed` includes an HTTP status or error type. `owner_lookup_failed` means the bot could not check permissions. `delivery_failed` reports a rejected group reply or private edit. `skipped` with `reason=oversized` counts targets too long to send. |
| `ERROR` | `polling_failed` has no update ID. `resolution_failed` means a resolver stopped processing the message. For a channel rejection or unexpected update failure, check `stage`, `error` and `source` when present. |
| `CRITICAL` | `bot_failed` means the process is exiting. For `InvalidToken`, check the configured bot token. |

Dependency warnings and errors use `event=dependency` with the logger name,
source location and exception type when available. The bot omits the original
library message because it can contain an entire Telegram update or a token.

Updates excluded by Telegram or the bot's handler filters never reach the
message handler. Enabling debug logging cannot show those updates.

## Class diagram

```mermaid
classDiagram
    direction LR
    namespace Domain {
        class MessageLinks {
            +route() Route
            +plan(resolved) DeliveryPlan
        }
        class DeliveryPlan {
            <<union>>
            Ignore
            Reply
            Edit
        }
    }
    namespace Application {
        class CleanLinks {
            +execute(message) DeliveryPlan
        }
        class LinkResolver {
            <<interface>>
            +resolve(urls) mapping
        }
    }
    namespace Adapters {
        class TelegramAdapter {
            +handle(update, context)
            +apply(message, links, plan, counts)
        }
        class BilibiliResolver {
            +resolve(urls) mapping
        }
        class XResolver {
            +resolve(urls) mapping
        }
        class TikTokResolver {
            +resolve(urls) mapping
        }
    }
    namespace Infrastructure {
        class Logger
        class LogRecord {
            level
            event
            update_id
            fields
        }
        class BotFormatter {
            +format(record) text
        }
    }
    TelegramAdapter --> CleanLinks : requests plan
    CleanLinks --> MessageLinks : asks for route and plan
    MessageLinks ..> DeliveryPlan : creates
    CleanLinks --> "0..*" LinkResolver : resolves in order
    BilibiliResolver ..|> LinkResolver
    XResolver ..|> LinkResolver
    TikTokResolver ..|> LinkResolver
    TelegramAdapter ..> Logger : delivery outcomes
    BilibiliResolver ..> Logger : lookup outcomes
    XResolver ..> Logger : matches
    TikTokResolver ..> Logger : matches
    Logger ..> LogRecord : creates
    BotFormatter ..> LogRecord : reads
```

## Sequence diagram

```mermaid
sequenceDiagram
    participant T as TelegramAdapter
    participant C as CleanLinks
    participant D as MessageLinks
    participant R as LinkResolver
    participant A as Telegram API
    participant L as Logger
    Note over T,L: One update ID follows the message, including concurrent lookups
    break No links
        T->>L: DEBUG skipped, no links
    end
    opt Private message with an uncached connection
        T->>A: Check business connection
        break Telegram rejects the lookup
            A-->>T: Rejected
            T->>L: WARNING owner lookup rejected
        end
        A-->>T: Owner and permissions
    end
    T->>C: execute(message)
    C->>D: route()
    alt Ineligible sender
        D-->>C: Ignore
        C-->>T: Ignore
    else Eligible sender
        D-->>C: Reply or Edit
        loop While unresolved links and resolvers remain
            C->>R: resolve(remaining originals)
            R->>L: DEBUG matches and cache use, WARNING lookup failure
            R-->>C: Resolved links
        end
        C->>D: plan(resolved)
        D-->>C: Ignore, Reply or Edit
        C-->>T: Delivery plan
    end
    alt Ignore
        T->>L: DEBUG ineligible sender or no changes
    else Reply or Edit
        loop Each reply or one edit
            T->>A: Send reply or edit text or caption
            break Delivery failed
                A-->>T: Error
                T->>L: WARNING or ERROR with stage, error type and confirmed sends
            end
            A-->>T: Success
        end
        T->>L: INFO scope, action, counts and elapsed time
    end
```

## Decisions

- **Confirm delivery at the Telegram boundary.** Only the adapter knows how many
  replies Telegram accepted. If the second send fails, log one failure with
  `replies_sent=1`. Keep routing, planning and the resolver interface unchanged.
- **Keep normal traffic quiet.** Default to `INFO` for polling lifecycle,
  connection permission changes and confirmed deliveries. Use `DEBUG` for skips
  and resolver details. Warn on failed lookups and handled rejections. Report
  polling failures and errors forwarded to the application once at `ERROR`.
- **Correlate by update ID.** Task-local context links concurrent lookups to
  delivery without logging chat, user or connection IDs. Use UTC timestamps and
  single-line fields so the same output works in a terminal and the systemd journal.
- **Limit error details.** Prefer the failing stage, error type and status code
  over raw exceptions, request URLs or update data. Telegram and HTTP libraries
  can include credentials, private links or message text even in error output.

# Third-party services

Signmaster itself has no licence fees or cloud account. Some integrations use outside services
that need an account, app approval or a paid plan. Check each provider's current terms before you
rely on them; they change often.

| Integration | Account needed | Cost | Notes |
|---|---|---|---|
| RSS or Atom feeds | No | Free | Respect each publisher's terms for public display |
| Weather (Open-Meteo) | No | Free for non-commercial use | Commercial use needs an Open-Meteo API plan |
| Rain radar (RainViewer) | No | Free tier | Map tiles from RainViewer; attribution is shown on screen |
| JSON URL, push data | No | Free | Your own systems |
| Quotes | No | Free | Built-in public-domain quotes, or your own list |
| QR codes | No | Free | Generated on your server |
| Google Sheets | Optional Google Cloud API key | Free within Google's quota | Sheets shared "anyone with the link" need no key |
| Google Slides | No | Free | The presentation must be published to the web |
| Google and Outlook calendars (iCal) | No | Free | Uses the calendar's secret iCal address |
| Microsoft 365 (Graph) | Microsoft Entra ID app registration | Included with Microsoft 365 | Needs an administrator to grant consent |
| PowerPoint, Word, Excel online | No | Included with Microsoft 365 | The file must be shared with an embed link |
| Power BI | Power BI account | "Publish to web" is free; secure embeds need Power BI Pro or Premium licences | "Publish to web" makes the report public |
| Salesforce | Connected app with client credentials | Included with Salesforce editions that have API access | Uses API calls from your org's allowance |
| Instagram (Instagram Login) | Instagram professional account and a Meta app | Free | Meta app review may be needed for some uses; long-lived tokens last 60 days and Signmaster renews them automatically |
| Instagram Business (Facebook) | Business account linked to a Facebook Page, Meta app | Free | As above |
| LinkedIn page | LinkedIn developer app with Community Management API access | Free | LinkedIn must approve the app, which can take weeks. Tokens last 60 days; with a refresh token (for apps LinkedIn approves for programmatic refresh) Signmaster renews them automatically |
| X (Twitter) | X developer account | **Paid**: reading posts needs a paid X API plan | The free tier can't read posts |
| Square | Square developer application (access token with ITEMS_READ) | Free | |
| Shopify | Custom app with read_products and read_inventory | Free | |
| Lightspeed Retail (X-Series) | Personal token | Included | Built from Lightspeed's published API description; not yet tried against a live store |
| Email alerts | Any SMTP server (Microsoft 365, Google Workspace, your own) | Usually included | Google needs an app password |
| Teams and Slack alerts | A channel webhook | Free | Teams: Workflows "post to a channel when a webhook request is received" |
| SMS alerts (Twilio) | Twilio account and phone number | **Paid** per message | |
| Writing help (Claude, Anthropic) | Anthropic API key from the Claude Console | **Paid** per use, billed by Anthropic | Off until an admin saves a key; only text being worked on is sent |
| Sign in with Apple (optional) | Apple Developer Program membership | **Paid** yearly membership from Apple | Needs an https address on a real domain |
| YouTube | Optional YouTube Data API key | Free within Google's quota | Channel IDs work without a key |

## Building and distributing the players

| Item | Needed for | Cost |
|---|---|---|
| Windows code-signing certificate | Removing SmartScreen warnings from the Windows installers | Paid, from a certificate authority |
| Apple Developer Program | Not needed: there is no macOS or iOS player yet | |
| Google Play developer account | Publishing the Android player in Google Play (optional; the APK can be installed directly) | One-off fee |
| Samsung Tizen certificate | Installing the Tizen player on Samsung signage displays | Free Samsung account; certificate tied to display DUIDs |
| Samsung Smart Signage partner program | Distributing the Tizen app widely | Free, by application |
| LG webOS Signage developer access | Packaging and distributing the webOS player | Free, by application |
| BrightSign | Nothing extra | Free |

## Bundled open-source components

The dashboard, player and server are built on open-source libraries under permissive licences
(MIT, BSD, Apache 2.0). The fonts in the font library are under the SIL Open Font License 1.1 or
Apache 2.0; each font's licence is listed in `fonts.json` next to the font files after a build.
ffmpeg (LGPL/GPL) is installed separately on Linux and Docker, and bundled by the Windows server
installer when it is present at build time.

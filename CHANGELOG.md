# Changelog

This package is generated from the two Metric Sensei APIs' contracts, so its changes are theirs. Each
package version is the later of the two API versions it was made for (an API version dated YYYY-MM-DD
gives package version YYYY.MMDD.0; a third part above 0 is a later version that day, or new package
files for the same contracts).
Every API version stays callable until it is retired: pin one with `version=` to keep its behaviour.

## Package changes

- 2026-12-01: Minimum language versions raised to ones still supported by their makers: Python 3.11, Node.js 22, Go 1.26, PHP 8.2 and .NET 10 (Java stays at 17). Every earlier minimum had reached its end of support. Older runtimes keep working with the package versions released before this date.

## 2026-12-05

### API/MCP Gateway

- Product Manager (new, for clients with Product Manager on): products_* tools read product health, product issues across sales channels with guides on fixing each, products with what each feed sends, and product feeds with their runs. They only read: fixes, feed changes and syncs are made on the admin page or through the Admin API.
- Sales channel catalogs: merchant_product_statuses (each Merchant Center product's status and issues by destination); meta_catalog_* (Meta Commerce catalogs, items, diagnostics, setup checks and item updates); microsoft_merchant_* (Microsoft Merchant Center stores, products, statuses and product updates); pinterest_catalog_* (Pinterest catalogs, feeds, items and item issues, and item updates); tiktok_shop_list_shops, tiktok_shop_list_products, tiktok_shop_get_product, tiktok_shop_setup_checks, tiktok_shop_update_product and tiktok_shop_update_prices. Each update tool works only on a data source connected with Allow changes.
- Typeform tools (typeform_*, read-only, for clients with a Typeform data source): the account, its forms, responses as leads (only the email and phone answers, hidden UTM and click-ID fields and times; no other answer is ever read out or kept) and live events (typeform_list_live_events, typeform_get_live_event, typeform_live_events_status).
- Google Ads: ads_tag_links (new, write, confirm) adds adgroupid={adgroupid}&creative={creative}&ms_gc={gclid} to the account's final URL suffix and to every campaign suffix that is set, keeping what is there; undo: true removes them again. Without confirm it changes nothing and shows Google's dry run.

## 2026-12-03

### Admin API (breaking: pin the earlier version to keep the old behaviour)

- A moment that hasn't happened yet (never read, not finished, not acknowledged) is now left out of answers instead of answered as an empty text, so every ..._at field that is there is an RFC 3339 date-time, as the contract says. No ..._at field in an answer is required any more.

## 2026-11-30

### Admin API (breaking: pin the earlier version to keep the old behaviour)

- The older personal tokens and per-client API/MCP Gateway keys were retired: refused with 401 key_retired. list_my_gateway_keys, list_my_api_tokens and list_gateway_keys and their create and revoke operations are gone; list_my_api_keys no longer answers older or plain_sunset; a client's key rule is any or signed_only.

## 2026-11-23

### Admin API

- Data source accounts are saved: list_data_source_accounts answers the list saved at the last check, without calling the platform, and adds check plus each service's checked_at, check_problem and not_checked. check_data_source_accounts (new) reads the accounts again as a background job, get_data_source_accounts_check (new) is its status, and a check also runs once after a data source is added or saved. A failed or partial check keeps the last good list and changes no mapping, limit or hold.
- Google data sources: set_data_source_customer_match (new) marks a client as not eligible for Customer Match. The account list check adds waiting and rate_limited, each problem says rate_limited, each mapped Google Ads account can carry access (how it is read and why), and get_data_source_setup adds customer_match.
- start_data_source_sign_in: Meta takes login: business (the default and strongly recommended) or personal. A personal login stops after about 60 days or when that person loses access, and is refused while no personal login configuration is set up.

## 2026-11-22

### Admin API (breaking: pin the earlier version to keep the old behaviour)

- Look up (lookup_visitor) now answers masked: contact details and caller numbers are masked; hashes, internal IDs, IP addresses, networks and other platforms' IDs are no longer returned.

## 2026-11-21

### API/MCP Gateway

- Direct path: a call with your own API key, OAuth app or personal API token now returns what the data source returned, for any client and connection you can use. Personal and sensitive fields are no longer masked or removed on these reads; live credentials and card details still are. Each view of personal data is noted in the client's activity log.
- API Gateway access: calling the gateway with an API key, OAuth app or personal token now needs this per-person permission in the client, which nobody has until an admin grants it, admins included. Without it the call answers 403 no_gateway_access.
- Call Tracking: with API Gateway access, callers' numbers and text senders are returned in full whatever your role, and calls_get_recording gives a short-lived link to a call's recording. Each recording or transcript read is written to the activity log.
- Call Tracking: calls_list_texts includes the message.
- Call Tracking: calls_update_website takes caller_matching, call_tail_minutes, call_cooldown_minutes and caller_keep_months.
- Landing pages by ad platform: tiktok_ads_landing_pages, linkedin_ads_landing_pages, pinterest_ads_landing_pages, snapchat_ads_landing_pages, reddit_ads_landing_pages and amazon_ads_landing_pages (read-only, paged with limit and cursor).
- Website Optimizer: optimizer_speed_overview (read-only) is a website's Speed summary: each watched page's newest phone and desktop scores, Core Web Vitals from real Chrome users and each page type's average phone score.
- data_line_costs takes cost_order: which connected source's cost wins after Product costs (netsuite, quickbooks, hubspot, shopify; sources left out follow in that order).
- customers_search takes by_id, mailchimp_search_subscribers takes exact (only exact matches) and pagespeed_run_test takes report (the full report).
- SEO: seo_publish_content (a write tool) records a brief's page as published and starts tracking its keyword; seo_keyword_ideas takes filters: include, exclude, min_cpc, max_cpc, max_volume, min_difficulty, intent, serp_feature, min_words and max_words.
- data_line_costs takes hubspot_source: a HubSpot data source whose product cost of goods sold counts, matched by SKU (after QuickBooks and before Shopify by default).
- Change history: meta_ads_list_activities (an ad account's activity log, paged with limit and cursor) and microsoft_ads_change_history (what was added, changed or deleted in an account's search campaigns, with old and new values). Who made a change is returned only on your own API key, OAuth app or personal token.
- data_join (read-only) blends two stored tables on up to three keys (date, campaign ...) and says how many keys matched and how many were found on one side only; Dashboards' blended datasets use it.
- data_lead_sources (read-only) says where each lead (Neos intake) came from: its first and last touch among the same person's stored calls, forms and chats in the 90 days before it, or a summary by source; data_query and data_datasets have call_tracking_calls (Call Tracking's own calls).
- data_datasets takes datasets (tables to describe in full, each column with what it means) and answers join_map (the keys many tables share, such as the person's ms_customer_id, an ad click, a SKU or a campaign, the links between two tables, each exact or likely, join rules and the tools for common joined questions), each stored table's joins and not_stored (the tables with nothing stored yet, by name); datasets now lists only the tables with something stored, plus those asked for.

## 2026-11-15.2

### Admin API (breaking: pin the earlier version to keep the old behaviour)

- list_agency_platform_changes names each client with client, as every other answer does, instead of client_id (which the API keeps for sign-in apps' credentials). Calls pinned to 2026-11-15 still get client_id.
- Answers are part of the recorded contract: a removed or retyped answer field now always comes with a new version.

## 2026-11-15

### Admin API (breaking: pin the earlier version to keep the old behaviour)

- Integrations built for particular clients are no longer part of the public contract: their data source types, service names and setup operations are left out of the contract, the guide, the tool lists and the SDKs. Two setup operations, one data source type, one service name and the new_key argument of save_data_source were removed from the contract.
- Support (new): ask Metric Sensei's support team for help and follow the answers. create_my_support_request, create_client_support_request and create_agency_support_request open a request (subject, message, type: question, problem, billing, idea or security for a vulnerability or abuse report; page, up to 3 screenshots and support_pin, your own support PIN, which marks it pin_verified); list_my_support_requests, list_client_support_requests and list_agency_support_requests list them with their status and unread answers; get_support_request reads the conversation, reply_to_support_request adds a reply (with screenshots) and close_support_request closes it; count_my_unread_support_answers counts unread answers; search_help_articles searches the help articles.
- get_my_profile and update_my_profile answer phone_verified and phone_verification_required: once texts are set up, a phone number must be verified with a texted code on the admin page's Profile tab, and missing lists phone_verified until it is. Changing a verified phone number needs a recent sign-in on the admin page.
- SEO Site facts: find_old_details (POST /clients/{client}/seo/find-old-details, paid, one lookup per earlier address or phone) lists the pages that still show the business's old address or phone.

## 2026-11-14

### API/MCP Gateway

- Analytics: analytics_save_experiment takes audience (devices, visitor, channels, sources, landing pages) and mde_pct, and a variant's url makes a split-URL test; analytics_experiment_results takes breakdown (device, channel, visitor) and answers a sample-ratio check (srm) and a duration estimate.
- SEO Site facts: seo_site_facts, seo_set_site_facts, seo_check_site_facts, seo_lookup_listings (paid, Google Maps listing and duplicates plus Yelp) and seo_mark_listing check that the business's name, address, phone, hours, website and open/closed status match on the website, Business Profile, Facebook, Google Maps and Yelp. gbp_get_google_updated reads what Google changed on a Business Profile location by itself.
- LinkedIn Ads, Pinterest Ads, Snapchat Ads and Reddit Ads tools: accounts, campaigns, a daily results report and setup checks for each (and linkedin_ads_list_conversions).
- data_query takes convert_to (a currency code, or reporting for the client's reporting currency) and converts money columns with the European Central Bank's rate for each row's day.
- conversions_qualify_leads asks AI to suggest labels for recent leads; a person accepts them on the admin page or through the Admin API.
- Call Tracking tools (calls_*): tracking numbers, the call log, marking calls as leads and the client's call settings, for clients with Call Tracking on. Number swapping on websites: calls_list_websites and calls_update_website, and calls_buy_number / calls_update_number take website, show_when and record. Recordings: calls_get_transcript (what was said, topics and AI notes), calls_accept_suggestion (mark a call as its AI notes suggest) and calls_delete_recording.
- Website security tools (Network Monitoring): nms_security_overview, nms_security_site, nms_security_findings and nms_security_changes read the grades, findings and changes of websites the client proved it owns.
- Ad Planner (new, for clients with Ad Planner on): adplanner_* tools for suggested ad campaigns (list, read, export, suggest, set a website's brief) and the ad manager (review, findings, pacing with a budget simulator, alerts, watch rules); they never change an ad account. Google Ads: ads_keyword_ideas, ads_list_recommendations, ads_apply_recommendation and ads_dismiss_recommendation. Microsoft Advertising: microsoft_ads_keyword_ideas, microsoft_ads_create_ad_group and microsoft_ads_create_search_ad (created paused).
- data_line_costs (new): each Shopify order line's item cost from stored data, worked out in one query (the client's Product costs, then NetSuite's item costs by SKU or barcode, then Shopify's cost per item on the order's day); pages by cursor.
- Paused drafts on LinkedIn, Pinterest, Reddit and Snapchat Ads: linkedin_ads_create_campaign_group, linkedin_ads_create_campaign, pinterest_ads_create_campaign, pinterest_ads_create_ad_group, reddit_ads_create_campaign, reddit_ads_create_ad_group, snapchat_ads_create_campaign and snapchat_ads_create_ad_squad. They work only on a data source connected with "Also create paused drafts", always create things paused (LinkedIn: as drafts) and never change or turn on anything that exists.
- QuickBooks Online tools (quickbooks_*, read-only): the company, products and services with their costs (quickbooks_item_costs: purchase cost and the average cost from the inventory valuation), customers, vendors, accounts, sales and purchase transactions, reports (Profit and Loss and others) and a read-only query. data_line_costs takes quickbooks_source and quickbooks_basis (average or purchase): QuickBooks item costs come after NetSuite's and before Shopify's.
- Call Tracking: calls_update_website takes pool_paid_only (pool numbers only for visitors from paid ads) and auto_pool_budget (the monthly cap of automatic pool sizing, which only a person on the admin page or the Admin API turns on); calls_list_websites shows what automatic sizing did.
- SEO: seo_change_markers lists the platform changes (Google ranking updates, announced changes of connected platforms) to mark on rank charts.
- Formstack tools (formstack_*, read-only): forms and their fields, submissions with the person's details, UTMs and click ID, partial submissions, submission counts (answered from stored data first) and live events (formstack_list_live_events, formstack_get_live_event, formstack_live_events_status: each new submission as it is sent). Data sources use a Formstack Personal Access Token on Formstack's newest API (V2025) or Connect Formstack (V2); times are UTC.
- SEO Site facts: seo_find_old_details (paid, one lookup per earlier address or phone) lists the pages that still show the business's old address or phone; seo_site_facts answers them as old_details.
- merchant_list_products answers each product's sale_price and sale_price_effective (the sale's start and end), so the price a shopper pays can be worked out.
- Call Tracking: calls_overview takes website (only calls credited to that website's visitors) and by (channel, source_medium, campaign or touch), answering by_marketing rows with each one's qualified calls' value. Offline Conversions rules can trigger on Call Tracking calls (tracked_call): their length, outcome, first-time caller, mark and value.
- Sales channels: analytics_standard_report takes report sales_channels (sales by channel and by B2B / B2C), and data_datasets lists order_links (one client's orders linked across its stores, marketplaces, ERP and CRM, with how each link was made), readable on a data source where you may read any of the services it is built from.
- Neos tools (neos_*, for law firms on Assembly Software's Neos): intakes and cases (neos_list_intakes, neos_list_cases, and neos_intake_summary and neos_case_summary, which count them by marketing source, case type, stage, status, staff or month and are answered from stored data first), neos_find_by_phone, neos_reference, neos_operations with neos_get for any other read, and neos_setup_checks. neos_create_intake, neos_log_call and neos_write change the firm's Neos, on a connection that allows writes. Answers leave out names, phone numbers and identity numbers.
- Google Ads: ads_calls lists the phone calls from call assets, call-only ads and website forwarding numbers (when, how long, answered or missed).
- Call Tracking: calls_list_texts lists the texts received by tracking numbers; calls_buy_number and calls_update_number take text_forward, text_emails and text_sms (where a number's texts are sent on); calls_list_calls and calls_overview take include (own, outside or all) to add calls to the client's CallRail numbers.
- SEO: saved keyword lists (seo_save_keyword_list, seo_keyword_lists, seo_keyword_list, seo_remove_keyword_list), seo_find_location, seo_setup_suggestions, seo_rank_pages, seo_rank_cannibalization, seo_content_decay, seo_core_web_vitals, seo_local_grid_trend, seo_page_gap, Google reviews (seo_reviews, and seo_ai_review_reply for an AI reply draft that is never posted), seo_content_draft (an AI first draft of a saved brief, never published) and the paid lookups seo_top_pages, seo_domain_trend and seo_broken_backlinks. seo_check_ai_visibility takes engines and seo_report_pdf takes link_days.
- Analytics: analytics_standard_report has the reports advertising_snapshot, budget_projection, campaign_cost_check, cost_by_source, first_visit_cohorts, key_event_paths, key_event_performance, lead_acquisition and lead_loss.
- Stored data: data_query and data_datasets have neos_intakes, neos_cases, salesforce_orders, netsuite_sales and call_texts.

### Admin API (breaking: pin the earlier version to keep the old behaviour; no longer served: It was only ever on the test environment and is no longer served. Use the latest version (leave the version out).)

- Deleting a client, an agency, a website or a dataset holds it for 7 days first: the delete answers 202 with a scheduled deletion (delete_tracked_site and delete_dataset answered 200/204 before). Nothing is removed meanwhile, the account's admins are emailed daily, and restore_scheduled_deletion puts it back; then it is deleted for good in every service.
- delete_client and delete_agency are new (agency admins; confirm= the name or ID), and spin_off_client moves a client into an account of its own instead of deleting it.
- list_client_scheduled_deletions, list_agency_scheduled_deletions and list_my_scheduled_deletions show what is held; clients, agencies, data sources and datasets carry deleting_at while held.
- Dashboards alerts and goals: list_dashboard_alerts, create_dashboard_alert, get_dashboard_alert, replace_dashboard_alert, delete_dashboard_alert and test_dashboard_alert (alerts on a tile by email, Slack or Teams, or a signed webhook) and list_dashboard_goals (tiles with a target and their pace). save_data_source takes type chat_webhook (Slack or Teams). Reports and daily emails can post to Slack or Teams.
- Analytics: read-only shared links to a website's reports (list_analytics_share_links, create_analytics_share_link, delete_analytics_share_link); A/B tests take an audience, split-URL variants (a variant's url) and mde_pct, and get_analytics_experiment answers a sample-ratio check (srm), a duration estimate and, with breakdown, results per device, channel or new/returning visitor.
- Dashboards: set_dashboard_public_link_ai lets a public link's visitors ask AI questions about the dashboard (off by default; admins; scope rows or tools, tiles, lookback_days, per_day).
- SEO Site facts: seo_site_facts, seo_set_site_facts, seo_check_site_facts, seo_lookup_listings (paid; also at /clients/{client}/seo/...) and seo_mark_listing check the business's name, address, phone, hours, website and open/closed status across the website, Business Profile, Facebook, Google Maps and Yelp.
- Analytics: replays list filters (signal, error, element, device, browser, country, channel, entry_page, goal, new_visitor, min_seconds, max_seconds) and sort; summarize_analytics_replays (AI summary of one or up to 20 recordings); recording comments (list_analytics_replay_comments, add_analytics_replay_comment, delete_analytics_replay_comment) and public links (share_analytics_replay); get_analytics_zones (what clicking each element is worth); heatmaps by kind (clicks or moves) narrowed by device, channel or an A/B variant, and heatmap links that compare two sides.
- Clients have a reporting_currency (update_client; empty by default). The gateway's data_query converts money into it with convert_to, using the European Central Bank's rate for each row's day.
- Offline Conversions: qualify_conversion_leads asks AI to suggest a label (qualified, junk or unsure) and a value for recent leads; accept_conversion_lead_quality saves the labels a person accepts, and rules can test the fields quality and quality_value. Rules take corrections (on by default for new rules): cancelled, refunded or lost orders and deals are retracted and changed values restated on Google Ads, Microsoft Ads and GA4; the log shows them as corrected.
- Data sources: LinkedIn Ads, Pinterest Ads, Snapchat Ads and Reddit Ads connect with start_data_source_sign_in; conversions: true also asks to send Offline Conversions to them. Scheduled reports can write into Google Sheets (destination type sheets).
- Reports: set_report_public_link_ai lets a report's public link visitors ask AI questions about the report (off by default; admins; scope rows or tools, tiles as section IDs, lookback_days, per_day); while it is on, a browser opening the link gets a page with Download and the questions, and ?download=1 still gives the file.
- Call Tracking: tracking numbers bought for a client (search_available_numbers, buy_tracking_number, get/update/release_tracking_number), the call log (list_calls, get_call, mark_call), get_calls_overview, get/update_call_settings and list_call_tracking_changes, under /clients/{client}/calls/... Number swapping on websites: list_call_tracking_websites and update_call_tracking_website (the page's own numbers to swap, CSS classes, hold time), and tracking numbers take website and show_when (pool numbers held per visitor, source numbers shown by rule). Recordings: get_call_recording (a 10-minute link that plays it), get_call_transcript (lines, topics and AI notes), accept_call_suggestion and delete_call_recording; call settings take record_calls, recording_notice, missed_action, transcribe, ai_notes, keywords and keep_recordings_days, and tracking numbers take record.
- Website security: prove a website is the client's (list_website_proofs, add_website_proof, verify_website_proof, delete_website_proof at /clients/{client}/website-ownership: a DNS TXT record or a file), then Network Monitoring scans proved websites passively every day: nms_security_overview, nms_security_site, nms_security_findings and nms_security_changes read grades, findings and changes; save_security_site, delete_security_site, security_scan_now, security_accept_risk and security_unaccept_risk set it up (admins).
- Ad Planner (new): suggested ad campaigns per website (list, get, change, export for each network's bulk tool, suggest in the background), sending a suggestion to Google Ads, Microsoft Advertising or Meta as paused drafts (client admins with their own credential only), and the ad manager: reviews with audit scores, findings (dismiss, apply), pacing with a budget simulator, alerts, watch rules, settings and the audit PDF. Under /clients/{client}/ad-planner.
- Analytics: get_product_costs and import_product_costs keep a website's own item costs (a CSV or rows: by variant, SKU, product, product type, vendor or all, from a date; up to 200,000 rows, stored in the data warehouse) for the store reports' gross margin; the reports profitability (gross margin, CM1, CM2, net profit), product_profitability and gross_margin_weekly use them with NetSuite's and Shopify's item costs and Shopify Payments' actual fees, and the website's costs setting takes shipping_by_country, handling_per_order, handling_per_unit, monthly_expenses and netsuite_cost.
- Planned maintenance: get_release_notes lists announced maintenance windows with their release notes (and whether you have unread notes) and mark_release_notes_read marks them read; the platform status answer has upcoming_maintenance and a part state maintenance; get_my_notifications / set_my_notifications take maintenance (emails about scheduled maintenance, on by default).
- Website Optimizer: a launch check for a site move or redesign (get/set/clear_optimizer_launch_check, take_optimizer_launch_snapshot, run_optimizer_launch_check: old addresses checked against the new site for broken pages, wrong redirects, chains, noindex and lost tags) and list_optimizer_page_changes (watched pages' title, description, canonical, robots, H1 and tags, by day). update_optimizer_site takes expected_tags (the tags and events each page should have) and feed_alerts (product feed limits: not_showing_pct, jump); its checks also report tags set up twice, missing from some pages or sending conversions as a page loads.
- Analytics: new standard reports pixel_check (ad pixels that really fired, fired twice or before consent; purchases without value) and lead_delivery (the website's form leads matched with HubSpot or Salesforce: delivered, missing, repeats, spam, contact and visitor ID caught). Internal traffic rules take testing: true to mark matching visits instead of dropping them, and ?msa_test=1 marks a browser's visits as tests (Realtime only).
- Offline Conversions: update_conversions_settings takes lead_notices (an email per new website form lead to chosen people and addresses; never contact details, never for spam). Website form submits with a strong spam signal (sent within 2 seconds of the page opening) are never sent.
- Platform changes: list_platform_changes, get_platform_change and set_platform_change_state give a client the official changes from Shopify, Google, Meta and Microsoft (drafted by AI from each official announcement), each with the client's verdict (act, check or none) and why; get_/set_platform_change_settings choose email and a Slack or Teams source; list_agency_platform_changes shows which of an agency's clients each change affects. get_/set_my_notifications add change_notices.
- start_data_source_sign_in takes drafts for LinkedIn, Pinterest, Reddit and Snapchat Ads: the sign-in also asks for permission to create campaigns, so a client admin can send Ad Planner suggestions there as paused drafts.
- QuickBooks Online data sources (type quickbooks): start_data_source_sign_in opens Intuit's sign-in; an admin of the company approves, one data source is one QuickBooks Online company, read only, and the sign-in is kept fresh every 15 minutes.
- Call Tracking: update_call_tracking_website takes pool_paid_only (pool numbers only for visitors from paid ads), auto_pool (automatic pool sizing within a monthly cap, auto_pool_budget; turning it on needs confirm: true and a person, not an AI app); websites show what automatic sizing added, resting numbers and the hold it uses. A website's pool holds up to 500 numbers.
- SEO: seo_change_markers (GET /clients/{client}/seo/change-markers) lists the platform changes to mark on rank charts; get_dashboard_data answers carry markers (platform changes on the days the line and area tiles show).
- Formstack data sources (type formstack): save_data_source takes token (a Formstack Personal Access Token for Formstack's newest API, tried before saving) and form_passwords (encrypted forms' passwords, each tried on its form; an empty one removes it); start_data_source_sign_in with type formstack opens Connect Formstack for accounts without Formstack's Forms API add-on. Offline Conversions mappings take the event formstack_form.
- Faire data sources (type faire): start_data_source_sign_in with type faire opens Sign in with Faire (the brand's owner approves our app; the sign-in doesn't expire), or save_data_source takes access_token (an API token from Faire's Brand Portal, tried before saving). Every Faire order is a wholesale (B2B) order. Offline Conversions mappings take the event faire_order.

## 2026-11-13

### API/MCP Gateway (breaking: pin the earlier version to keep the old behaviour)

- Versions are now dates. Pin one with /v/<date>/... or the Metric-Sensei-Version header; numbered versions (/v<N>) are gone.
- Every error has one shape: {"error": {code, message, request_id, field, retryable, provider_status}}, and every answer carries Metric-Sensei-Request-Id.
- REST answers are the result itself, without the {"result": ...} wrapper.
- Tools come in toolsets: MCP lists a small default set; choose more with ?toolsets= or Metric-Sensei-Toolsets, find the rest with search_tools and describe_tool. GET /tools is paged and GET /toolsets is new.
- Every list takes limit and cursor and answers next_cursor and has_more; arguments use one spelling across all tools: start_date and end_date for days (YYYY-MM-DD), start_time and end_time for moments (RFC 3339 date-times), limit and cursor for paging. An argument's old name is refused with a message naming the new one. Arguments with a fixed set of values declare it, and yes/no arguments are booleans. The Excel tools are named after their service: microsoft_365_list_workbooks and microsoft_365_read_worksheet (were excel_list and excel_read).
- Tools that change something take an Idempotency-Key header (REST) or idempotency_key argument, so a retry is not done twice.
- An answer that is too large is cut to fit and marked truncated instead of failing.
- The rate limit is per credential and reported in RateLimit-Limit, RateLimit-Remaining and RateLimit-Reset.
- Removed: the /api/... addresses (use the same paths at the root), the X-API-Key header (use Authorization: Bearer) and the Metric-Sensei-Tenant header (use Metric-Sensei-Client).

### Admin API (breaking: pin the earlier version to keep the old behaviour; no longer served: Its deletes removed websites and datasets at once, without the 7-day restore window. Use the latest version (leave the version out).)

- Versions are now dates. Pin one with /v/<date>/... or the Metric-Sensei-Version header; numbered versions (/v<N>) are gone.
- Every error has one shape: {"error": {code, message, request_id, field, retryable, provider_status}}, shared with the API/MCP Gateway, and every answer carries Metric-Sensei-Request-Id.
- Every list takes limit (default 50, at most 200) and cursor and answers next_cursor and has_more; lists' own count and page knobs are gone.
- Every create and send takes an Idempotency-Key header (tool argument idempotency_key), so a retry is not done twice.
- MCP tools come in toolsets: a small default set is listed; choose more with ?toolsets= or Metric-Sensei-Toolsets, find the rest with search_tools and describe_tool. GET /toolsets, GET /tools and GET /tools/{name} are new.
- One rule for names: path values are nouns ({client}, {agency}, {data_source}, {connection}, {website} ...), operation names start with a verb, PATCH merges and PUT replaces, creates answer 201. Several operations and path values were renamed.
- People's roles are role: manager|user in a client and agency_admin|agency_user in an agency; account states are plain words.
- A website's Analytics is under /clients/{client}/tracked-sites/{website}/analytics/...; the older /attribution/sites and /attribution/conversions addresses are gone.
- SEO and Network Monitoring operations each have an address and a tool of their own (the same names as on the API/MCP Gateway) and answer without the {"result": ...} wrapper; /seo/{op} and /nms/{op} are gone.
- GET /clients/{client} and PATCH /clients/{client} are new. The served contract no longer shows internal fields; who may run an operation is x-required-roles.
- Each credential has its own rate limit, reported in RateLimit-Limit, RateLimit-Remaining and RateLimit-Reset; above it the answer is 429 rate_limited with Retry-After.
- Every GET takes fields= to return only some fields, and answers an ETag: If-None-Match gives 304, If-Match on a PUT, PATCH or DELETE gives 412 precondition_failed when the resource changed.
- An AI app's sign-in (OAuth) works on REST as well as on /mcp. Every ..._at field is a date-time; the activity log's roles are manager, user, agency_admin, admin and global.
- An operation that starts work which finishes later answers 202 with one job object: {"job": {id, status: queued|running|done|failed, status_url, result_url}}. Its own fields stay beside it, and reading status_url shows the same job.
- save_data_source takes one request shape per type of data source (a oneOf on type), each with its own fields and an example. The guide lists the types.
- The most used operations describe their answers field by field. An agency's ID is the field agency everywhere (it was agency_id in a few bodies and answers).
- Bulk operations: invite_client_users, set_client_users_access, invite_agency_users and set_agency_clients_service take up to 100 items and answer one result per item.
- create_sandbox_client makes an example client with made-up data that is never billed (sandbox: true on a client); get_sandbox_client and delete_sandbox_client show and remove it.
- SEO and Network Monitoring lists page like the gateway's tools: limit and cursor in, next_cursor and has_more out (or truncated where a list can only cap), dates as start_date/end_date and moments as RFC 3339 start_time/end_time. The do-not-send list (list_conversions_suppressions) pages with the service's own cursor.
- get_my_sign_in_options lists the social sign-ins your clients accept and whether each is connected to your account. Connecting and disconnecting are done on the admin page's Profile.

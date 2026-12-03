# App Store and Google Play listing drafts

**Status: DRAFT — NOT SUBMITTED.** These drafts cover the stage S2 video-launch build only. Store submission is a release-engineer and owner action under FP-DST, gated by #165, #166 and #168. These drafts must be re-checked against the [claims register](Claims_to_Evidence.md) and the actual release build before submission.

## 1. Platform limits and rules used

These were checked on 3 December 2026.

- **Google Play.** App name up to 30 characters, short description up to 80, full description up to 4,000 ([Play Console Help 9859152](https://support.google.com/googleplay/android-developer/answer/9859152)). The [metadata policy (9898842)](https://support.google.com/googleplay/android-developer/answer/9898842) forbids several things in the title, icon and developer name: performance or ranking claims, price or promotion text, and references to Google Play programs. It also forbids misleading claims, keyword repetition and unattributed testimonials in descriptions.
- **App Store.** The name and the subtitle may each be up to 30 characters ([App information](https://developer.apple.com/help/app-store-connect/reference/app-information/app-information)). Promotional text may be up to 170 characters, the description up to 4,000 characters and keywords up to 100 bytes ([Platform version information](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information)).
- **Repository requirements.**
  - DST-R-005: the Data safety answers must match the app's actual behavior and SDKs.
  - DST-R-006: account deletion needs an in-app path and the web deletion page.
  - DST-R-009: the content rating is answered by the owner, and "contains ads" becomes yes only when ads ship.
  - DST-R-010: the listing links the developer website root, the privacy policy and a support contact.
  - DST-D2: the policy pages are not yet hosted.

The character counts below were measured with Python `len()` when this was written.

## 2. Google Play

| Field | Draft | Length | Claims |
| --- | --- | --- | --- |
| App name | `KoloVibe: Short Videos` | 22 | — |
| Short description | `Watch, follow and share original short videos from creators in Liberia.` | 71 | C-01, C-03, C-41 |
| Category | Video Players & Editors, or Social **[OWNER INPUT REQUIRED]** | — | — |
| Contains ads | **No** for the S2 build (C-36 not built). It changes only when ads ship | — | C-36 |
| In-app purchases | None on `main` | — | C-26, C-29 |
| Content rating | **[OWNER INPUT REQUIRED]** (DST-R-009, DST-D3) | — | — |
| Privacy policy URL | **[OWNER INPUT REQUIRED]**: the hosted `/privacy` page (DST-D2) | — | — |
| Account deletion URL | **[OWNER INPUT REQUIRED]**: the hosted `/delete-account` page | — | C-19 |
| Support email | **[OWNER INPUT REQUIRED]** | — | — |

**Full description (draft):**

```text
KoloVibe is an app for original short videos from creators in Liberia.

WATCH
• Scroll Home for new videos, see your Following feed, and find what's trending in Explore.
• Search for creators you like.
• If your connection is slow, KoloVibe tells you and lets you try again.

FOLLOW AND SHARE
• Like videos and follow creators.
• Share a video link with friends. It opens in KoloVibe.

CREATE
• Upload videos from your phone's gallery. KoloVibe processes them for playback.
• Choose a cover image for each video.
• Confirm that the video is your own work before you post.
• Use Creator Studio to manage your videos and see how they perform.
• Changes to a published video's title, description or tags are reviewed before they show. Your approved version stays live in the meantime.

SAFETY AND FAIRNESS
• Uploads pass safety and copyright checks, and some are reviewed by people before they are shown.
• Report a video for spam, harassment, copyright or harmful content.
• Creators can see their account standing and appeal moderation decisions.

YOUR ACCOUNT, YOUR CHOICES
• Read the terms and privacy notice before you sign up.
• Marketing messages are off unless you choose them.
• See where you are signed in, and sign out other devices.
• Ask to delete your account from Settings.

KoloVibe does not pay for views and does not sell tickets or run ads in this version.
```

Claims: C-01 to C-07, C-08, C-10 to C-14, C-16 to C-19 and C-21. Before submission, confirm that C-19 is deployed in the release environment.

## 3. App Store

| Field | Draft | Length | Claims |
| --- | --- | --- | --- |
| Name | `KoloVibe: Short Videos` | 22 | — |
| Subtitle | `Original short videos` | 21 | C-01 |
| Promotional text | `Original short videos from creators in Liberia. Watch, follow and share what you love. Creators: upload your own work and see how it performs in Creator Studio.` | 160 | C-01, C-03, C-06, C-08, C-41 |
| Keywords | `short video,creators,Liberia,Monrovia,original,watch,share,follow,upload,clips` | 78 bytes | — |
| Primary category | Photo & Video, or Entertainment **[OWNER INPUT REQUIRED]** | — | — |
| Age rating | **[OWNER INPUT REQUIRED]** (DST-D3; App Review 1.2.1(a) creator-content controls, DST-R-016) | — | — |
| Privacy nutrition labels | Derive them from the DST-R-011 privacy manifests and the Data safety worksheet. Do not draft them from marketing copy | — | — |
| Support URL and privacy URL | **[OWNER INPUT REQUIRED]** (DST-D2) | — | — |

**Description:** reuse the Google Play full description above. The App Store does not show the "WATCH", "CREATE" style headings any differently, so keep them as plain text.

## 4. Screenshot and preview plan

| # | Screen (approved Figma or `main`) | Caption draft | Claims |
| --- | --- | --- | --- |
| 1 | Home feed | "Original short videos" | C-01 |
| 2 | Explore, trending | "Find what's trending" | C-01 |
| 3 | Creator profile and follow | "Follow creators you like" | C-03 |
| 4 | Upload with rights confirmation | "Post your own work" | C-06, C-10 |
| 5 | Creator Studio analytics | "See how your videos do" | C-08 |
| 6 | Report sheet | "Report what's wrong" | C-13 |
| 7 | Settings, privacy | "Your choices, in Settings" | C-17, C-21 |

Screenshots must come from the actual release build and use synthetic or consented content. No staging hostnames, test-account names or real users' personal data may appear. The Figma reviewer checks parity with the approved frames.

## 5. Localization

English first. Any other language version needs the owner-named Liberian reviewer panel ([strategy section 4](01_Business_and_Launch_Strategy.md#4-brand-voice)).

## 6. Later updates (do not use at S2)

- **S3:** add "Find local businesses, see hours, ask questions and read reviews" [C-23, C-24].
- **S4:** add "Discover events and reserve tickets" [C-25], with paid tickets [C-26] only when they are released.
- **S5:** ads and monetization copy needs its own review. The "Contains ads" answer and the Data safety answers must change in the same release.

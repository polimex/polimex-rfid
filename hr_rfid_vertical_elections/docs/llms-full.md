---
id: hr_rfid_vertical_elections
title: RFID Elections
module: hr_rfid_vertical_elections
module_version: 19.0.1.8.10
odoo_version: '19.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: HR RFID Vertical Elections
last_updated: '2027-01-01'
source_digest: sha256:52779af98439a0f52e25a1c9c26ea760ad866033b47c69fb6873678504b187ae
depends:
- hr_rfid
- bus
- onboarding
entities:
  primary: voting.session
  related:
  - hr.rfid.event.user
  - hr.rfid.workcode
  - ir.http
  - onboarding.onboarding
  - onboarding.onboarding.step
  - voting.vote
  - voting.display
  - voting.item
  - voting.participants
keywords:
- elections
- event
- http
- onboarding
- rfid
- session
- user
- vertical
- voting
- workcode
license: AGPL-3
author: Polimex Dev Team
category: Human Resources
installable: true
application: true
auto_install: false
counts:
  models: 10
  views: 14
  access_rules: 11
  record_rules: 5
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:ec28ab51ee368d72e0ac18b8d968e2c29031e7dfc85b2b118d57a98823b87cda
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:720e37391c79499d9aa2a0f9512e9030fc84dae14360cfde868a53ca49afa942
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Elections - `hr_rfid_vertical_elections` v19.0.1.8.10

HR RFID Vertical Elections

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_vertical_elections`
- **Version**: `19.0.1.8.10`
- **Category**: Human Resources
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: yes
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`, `bus`, `onboarding`

### README (verbatim)

#### RFID Elections

Open voting with cards at RFID terminals, with the result on a screen in the hall.

##### What it is for

A board, a council or a general meeting votes on one question at a time. Every
participant taps a card on a terminal and answers **Yes**, **No** or **Abstain**.
The screen in the hall shows the name of the session, the time that has passed and
the votes as they come, and the outcome when the time is over.

The voting is **not secret**: each vote keeps who cast it, how and when.

##### What it does

- Counts one vote for each participant in a session. When the same person votes
  again, the first vote stands; the passage itself is still recorded.
- Takes the vote of a participant with any of their cards, also one given to them as
  an employee.
- Accepts a vote only from the participants of the group, only at its terminals
  and only after the session was opened.
- Shows the outcome: **Yes** when there are more votes for than against, **No**
  otherwise (also when they are equal), **No votes cast** when nobody voted.
- Prints the result of a session.
- Repeats a voting: the new session is linked with the one it replaces.

It does not weigh votes, does not track a quorum, does not let one person vote for
another, and does not offer more answers than the three above.

##### What you need

- The module **HR RFID** with a controller whose readers have a keypad: the answer
  is the work code entered with the card.
- A screen with a web browser, for the hall. Optional.

##### Setting it up

1. In **Work codes** of HR RFID (under Access Control) create the three answers and choose for each
   its action: *Vote Yes*, *Vote No* or *Vote Abstain*.
2. **RFID Voting / Groups**: create the group, add who may vote and the terminals
   (doors) they vote at. The participants need cards that work there.
3. **RFID Voting / Displays**: create a display. Choose its colours and the text it
   shows while nobody votes, then press **Open display** on the computer of the
   screen, or open its address there. The address needs no login; **Generate a new
   URL** replaces it when somebody else has learned it.
4. **RFID Voting / Items**: describe what will be voted for.

The rights are given in the settings of the user, under the voting. An **operator**
prepares, opens and closes the sessions and sees the votes. A **manager** also sets
up the displays, the groups and the items, and may delete sessions.

The screen speaks the language of the user who created the display.

##### Using it

1. **RFID Voting / Sessions**: create a session with its date, group, display and
   question. The screen shows the sessions planned for the day. *Voting Time* and *Vote Results Time* are in seconds.
2. Open the session. The screen starts to count the time.
3. The participants tap their cards and enter their answers.
4. The screen closes the session when the time is over. Without a screen close it
   with the button.
5. The votes are behind the button in the session and in **RFID Voting / Votes**.

A session that is closed without a single vote goes back to draft and can be
opened again. Only one session can be open on a display at a time. When two are open
for the same people at the same terminal, on two displays, a vote goes to the one
opened last; better hold them one after the other.

##### The setup checklist

Until voting is set up, a checklist appears above the voting sessions
(**Vote Session**): configure a display, define the participants list, add the
voting items, then open the first session. Each step opens the screen where it
is done, and ticks itself off as soon as the thing exists - there is nothing to
mark by hand.

Close it with the **X** (you are asked to confirm) and it is gone for good for
everybody in the company. It has no effect on anything else.

##### Several companies

The displays, voting items, participants, voting sessions and votes of a company
are seen and changed only by users of that company. A vote belongs to the company
of its session. A record without a company is shared by all of them.

##### When something is not right

- **The card opens nothing and no vote comes**: the card has no access to the
  terminal, or the controller is not connected. See the events in HR RFID.
- **The passage is there, the vote is not**: the person is not in the group, the
  terminal is not in it, the session was not open yet, the work code has no voting
  action, the session has nothing to vote for, or the person has voted already.
- **The screen says that the page is not found**: its address was replaced. Open it
  again from the display.

##### License

AGPL-3. Author and maintainer: Polimex Dev Team, https://polimex.co


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_vertical_elections --stop-after-init
```

> **Application**: this module will appear as a top-level app in the Apps menu.


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.event.user` <a id='model-hr-rfid-event-user'></a>
Python class `HrRfidUserEvent` in `models/hr_rfid_event_user.py:6`.  Model.  Inherits: `hr.rfid.event.user`.

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - touches: `voting.vote`
- **`re_vote_event(self)`** - decorators: -
  - Count a passage that was recorded before it could be a vote.

### `hr.rfid.workcode` <a id='model-hr-rfid-workcode'></a>
Python class `HrRfidWorkcode` in `models/hr_rfid_workcode.py:6`.  Model.  Inherits: `hr.rfid.workcode`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `user_action` | Selection | User Action |  | ✓ |  |

### `ir.http` <a id='model-ir-http'></a>
Python class `IrHttp` in `models/ir_http.py:6`.  AbstractModel.  Inherits: `ir.http`.

### `onboarding.onboarding` <a id='model-onboarding-onboarding'></a>
Python class `OnboardingOnboarding` in `models/onboarding_onboarding.py:4`.  Model.  Inherits: `onboarding.onboarding`.

#### Notable methods

- **`action_close_panel_voting_setup(self)`** - decorators: `@api.model`
  - effects: `sudo`

### `onboarding.onboarding.step` <a id='model-onboarding-onboarding-step'></a>
Python class `OnboardingOnboardingStep` in `models/onboarding_onboarding_step.py:4`.  Model.  Inherits: `onboarding.onboarding.step`.

#### Notable methods

- **`action_open_step_voting_display(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_voting_participants(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_voting_items(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_voting_session(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`

### `voting.vote` <a id='model-voting-vote'></a>
Python class `Vote` in `models/vote.py:4`.  Model.  Description: *Voting Vote*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `voting_item_id` | Many2one → \`voting.item\` | Voting for | ✓ | ✓ | The question or motion this ballot answers. |
| `voting_session_id` | Many2one → \`voting.session\` | Voting Session | ✓ | ✓ | Session in which the ballot was cast. New ballots can only be created against an Open session; if the session is deleted, its ballots cascade-delete with it. |
| `voter_id` | Many2one → \`res.partner\` | Voter | ✓ | ✓ | Participant who cast this ballot. Uniqueness is enforced — one ballot per voter per session. |
| `vote` | Selection | Vote | ✓ | ✓ | Voter's answer. |
| `vote_event_id` | Many2one → \`hr.rfid.event.user\` | Vote Event |  | ✓ | The RFID Granted event recorded when the voter tapped their card on the terminal. Anchors the ballot to a physical action for audit purposes. |
| `vote_time` | Datetime | Vote Time |  | - | Exact moment the voter tapped their card (read from the linked RFID event). |

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``

### `voting.display` <a id='model-voting-display'></a>
Python class `VotingDisplay` in `models/voting_display.py:8`.  Model.  Inherits: `mail.thread`.  Description: *Voting Display*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name of the voting Display | ✓ | ✓ | Internal name of the kiosk display (e.g. 'Main Hall Kiosk', 'Board Room Tablet'). Shown at the side of the screen in the hall. |
| `description` | Html | Announcements |  | ✓ | HTML content shown on the kiosk while no session is open. Use it for rules, opening hours, or a welcome message. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns the display. Displays are isolated per company. |
| `voting_session_ids` | One2many → \`voting.session\` | Voting Display |  | ✓ | Sessions that have been hosted on this display. Used by the Sessions smart button on the form. |
| `short_code` | Char | Short Code | ✓ | ✓ | Short 8-character public identifier that appears in the kiosk URL (\`/voting_display/<short_code>/voting\`). Regenerate it to invalidate any printed/QR-coded links. |
| `access_token` | Char | Access Token | ✓ | ✓ | Internal UUID used by the bus to route real-time events to this display. Not shown in the URL; rotate via Regenerate Display Key. |
| `display_url` | Char | Voting Display URL |  | - | Full public URL of the kiosk page. Open this on the device that voters interact with. |
| `no_voting_background_color` | Char | No Voting Background Color |  | ✓ | Hex colour for the kiosk background when no session is active (default: teal). |
| `voting_background_color` | Char | Voting Background Color |  | ✓ | Hex colour for the kiosk background while a session is open (default: red). |
| `display_background_image` | Image | Background Image |  | ✓ | Optional image displayed behind the kiosk content. Falls back to the colour fields above when empty. |
| `voting_sessions_count` | Integer | Voting Sessions Count |  | - | Number of sessions ever hosted on this display. Updated automatically. |

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`regenerate_display_key(self)`** - decorators: -
  - effects: `write`
- **`_compute_voting_sessions_count(self)`** - decorators: `@api.depends`
  - touches: `voting.session`
- **`_compute_display_url(self)`** - decorators: `@api.depends`
- **`action_open_display_view(self)`** - decorators: -
- **`action_view_sessions(self)`** - decorators: -

### `voting.item` <a id='model-voting-item'></a>
Python class `VotingItem` in `models/voting_item.py:4`.  Model.  Inherits: `mail.thread`, `mail.activity.mixin`.  Description: *Voting Item*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name of the voting Item | ✓ | ✓ | Title of the question or motion (e.g. 'Approve 2026 budget'). Shown on the kiosk and on the audit report. |
| `short_description` | Text | Short Description |  | ✓ | Short summary of the question shown beside the title on the kiosk. Keep it under two sentences — the full motion goes into the Document field. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns the voting item. Items are isolated per company. |
| `document` | Html | Document |  | ✓ | Full text of the motion shown on the kiosk when the voter taps Read more. Use it for the legal wording, attached PDFs, or background information. |
| `voting_session_id` | One2many → \`voting.session\` | Voting Session |  | ✓ | Sessions that include this item. Read-only — managed from the session's Items list. |
| `vote_ids` | One2many → \`voting.vote\` | Votes |  | ✓ | Ballots cast for this item across all sessions. Useful for historical analysis of how the same motion fared over time. |

### `voting.participants` <a id='model-voting-participants'></a>
Python class `VotingParticipants` in `models/voting_participants.py:4`.  Model.  Inherits: `mail.thread`.  Description: *Voting Participants*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name of the voting Group | ✓ | ✓ | Label for this participants list (e.g. 'Board of Directors', 'Shareholders Class A'). Reused across multiple sessions. |
| `description` | Text | Description of the voting Group |  | ✓ | Optional notes about who this group represents — useful as context when assigning the group to a session. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns the participants list. Participants are isolated per company. |
| `participant_ids` | Many2many → \`res.partner\` | Participants | ✓ | ✓ | Contacts allowed to vote. Each participant identifies themselves at the kiosk by tapping their RFID card on one of the configured terminals. |
| `terminal_ids` | Many2many → \`hr.rfid.door\` | Terminals | ✓ | ✓ | RFID readers participants will tap to identify themselves before casting a ballot. Multiple terminals let voters spread across separate queues. |

### `voting.session` <a id='model-voting-session'></a>
Python class `VotingSession` in `models/voting_session.py:8`.  Model.  Inherits: `mail.thread`, `mail.activity.mixin`.  Description: *Voting Session*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name of the voting Session | ✓ | ✓ | Public title of the session shown on the kiosk header and in audit reports (e.g. '2026 Annual General Meeting'). |
| `description` | Text | Description |  | ✓ | Optional notes about the session. Printed in the report with the result, not shown on the screen in the hall. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns the session. Sessions are isolated per company; users only see sessions of their allowed companies. |
| `planned_date` | Date | Planned Vote Date | ✓ | ✓ | Calendar date the session is planned for. Used by filters and the calendar view; the actual start/end timestamps below are filled in when the session opens. |
| `start_datetime` | Datetime | Start Datetime |  | ✓ | Timestamp the session was actually opened. Set automatically when an admin clicks Open Session. |
| `end_datetime` | Datetime | End Datetime |  | ✓ | Timestamp the session was closed. Set automatically when an admin clicks Close Session. |
| `state` | Selection | State | ✓ | ✓ | Lifecycle of the session — Draft: not yet open, voters cannot cast ballots. Open: kiosk is accepting votes. Closed: results frozen. Re-Voted: this session was superseded by a new one (the kiosk shows the new one instead). |
| `new_session_id` | Many2one → \`voting.session\` | New Session |  | ✓ | If this session was re-voted, this is the replacement session that carries the new ballots. Set automatically by the Re-Vote button. |
| `old_session_id` | Many2one → \`voting.session\` | Old Session |  | ✓ | If this session is itself a re-vote, this links back to the original session whose results were superseded. |
| `participant_group_id` | Many2one → \`voting.participants\` | Participant Group | ✓ | ✓ | The participants list defining who can vote in this session. The same group can be reused across multiple sessions. |
| `item_ids` | Many2many → \`voting.item\` | Voting Items | ✓ | ✓ | What is voted for in this session. The votes are counted for the first one of the list; for another question create another session. |
| `display_id` | Many2one → \`voting.display\` | Display | ✓ | ✓ | The kiosk display that hosts this session. Only one session at a time may be Open for a given display — the framework enforces this on save. |
| `voting_time` | Integer | Voting Time |  | ✓ | Time in seconds for voting |
| `vote_results_time` | Integer | Vote Results Time |  | ✓ | Time in seconds for showing the vote results |
| `vote_ids` | One2many → \`voting.vote\` | Votes |  | ✓ | The votes cast in this session: who voted, for what and how. The voting is not secret. |
| `vote_yes` | Integer | Yes |  | - | Live count of Yes ballots in this session. |
| `vote_no` | Integer | No |  | - | Live count of No ballots in this session. |
| `vote_abstain` | Integer | Abstain |  | - | Live count of Abstain ballots in this session. |
| `vote_total` | Integer | All Votes |  | - | Total number of ballots cast in this session (Yes + No + Abstain). |
| `final_vote` | Selection | Final Vote |  | - | Aggregate outcome computed from the running tally. Yes if Yes > No; No otherwise; No votes cast if nobody voted. |

#### Notable methods

- **`action_vote_result_send(self)`** - decorators: -
  - Opens a wizard to compose an email, with relevant mail template loaded by default
  - effects: `with_context`
- **`_check_display_state(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_compute_votes(self)`** - decorators: `@api.depends`
- **`open_votes_action(self)`** - decorators: -
- **`button_open_voting_session(self)`** - decorators: -
  - effects: `write`
- **`button_close_voting_session(self)`** - decorators: -
  - effects: `write`
- **`notify_voting_session_state(self)`** - decorators: -
- **`button_re_voting_session(self)`** - decorators: -
  - effects: `write`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``


## Module Constants <a id='constants'></a>

No module-level UPPER_CASE constants are declared by this module.


## Module Helpers & Hooks <a id='helpers'></a>

Top-level functions that sit outside any Odoo model class. Use this section to answer 'how do I call this programmatically' and 'what happens at install/uninstall'.


### Public helpers

- **`VoteController.voting_main(self, short_code)`** (`@http.route`) - `controllers/voting.py:17`
  - effects: `sudo`, `with_context`
  - touches: `voting.display`
- **`VoteController.display_background_image(self, access_token)`** (`@http.route`) - `controllers/voting.py:30`
  - touches: `ir.binary`
- **`VoteController.get_existing_sessions(self, access_token)`** (`@http.route`) - `controllers/voting.py:38`
  - effects: `sudo`, `with_context`
  - touches: `voting.session`
- **`VoteController.session_close(self, access_token, session_id, **kwargs)`** (`@http.route`) - `controllers/voting.py:51`
  - effects: `message_post`

### Private helpers

- **`VoteController._fetch_sessions(self, display_id, access_token)`** - `controllers/voting.py:69`
  - Return the sudo-ed booking if it takes place in the room corresponding to the given access token
- **`VoteController._fetch_display_from_access_token(self, access_token)`** - `controllers/voting.py:79`
  - Return the sudo-ed record of the display corresponding to the given access token
  - effects: `sudo`
  - touches: `voting.display`


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `vote_session_view_search` | `voting.session` | - |  | `views/vote_session_views.xml` |
| `vote_session_view_calendar` | `voting.session` | - |  | `views/vote_session_views.xml` |
| `vote_session_view_list` | `voting.session` | - |  | `views/vote_session_views.xml` |
| `vote_session_view_kanban` | `voting.session` | - |  | `views/vote_session_views.xml` |
| `vote_session_view_form` | `voting.session` | - |  | `views/vote_session_views.xml` |
| `voting_display_view_list` | `voting.display` | - |  | `views/voting_display_views.xml` |
| `voting_display_view_form` | `voting.display` | - |  | `views/voting_display_views.xml` |
| `voting_item_view_list` | `voting.item` | - |  | `views/voting_item_views.xml` |
| `voting_item_view_form` | `voting.item` | - |  | `views/voting_item_views.xml` |
| `voting_participants_view_list` | `voting.participants` | - |  | `views/voting_participants_views.xml` |
| `voting_participants_view_form` | `voting.participants` | - |  | `views/voting_participants_views.xml` |
| `voting_vote_view_search` | `voting.vote` | - |  | `views/voting_vote_views.xml` |
| `voting_vote_view_list` | `voting.vote` | - |  | `views/voting_vote_views.xml` |
| `voting_vote_view_form` | `voting.vote` | - |  | `views/voting_vote_views.xml` |


## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


**Groups defined**: `group_operator`, `group_manager`


### Access rights (ir.model.access; v20: ir.access rows with a group)

| CSV id | Model | Group | R | W | C | D |
|---|---|---|---|---|---|---|

| `hr_rfid_vertical_elections.access_voting_item` | `hr_rfid_vertical_elections.model_voting_item` | `hr_rfid_vertical_elections.group_manager` | ✓ | ✓ | ✓ | ✓ |

| `hr_rfid_vertical_elections.access_voting_participants` | `hr_rfid_vertical_elections.model_voting_participants` | `hr_rfid_vertical_elections.group_manager` | ✓ | ✓ | ✓ | ✓ |

| `hr_rfid_vertical_elections.access_voting_session` | `hr_rfid_vertical_elections.model_voting_session` | `hr_rfid_vertical_elections.group_manager` | ✓ | ✓ | ✓ | ✓ |

| `hr_rfid_vertical_elections.access_voting_vote` | `hr_rfid_vertical_elections.model_voting_vote` | `hr_rfid_vertical_elections.group_manager` | ✓ |  |  |  |

| `hr_rfid_vertical_elections.access_voting_display` | `hr_rfid_vertical_elections.model_voting_display` | `hr_rfid_vertical_elections.group_manager` | ✓ | ✓ | ✓ | ✓ |

| `hr_rfid_vertical_elections.access_voting_item_operator` | `hr_rfid_vertical_elections.model_voting_item` | `hr_rfid_vertical_elections.group_operator` | ✓ |  |  |  |

| `hr_rfid_vertical_elections.access_voting_participants_operator` | `hr_rfid_vertical_elections.model_voting_participants` | `hr_rfid_vertical_elections.group_operator` | ✓ |  |  |  |

| `hr_rfid_vertical_elections.access_voting_session_operator` | `hr_rfid_vertical_elections.model_voting_session` | `hr_rfid_vertical_elections.group_operator` | ✓ | ✓ | ✓ |  |

| `hr_rfid_vertical_elections.access_voting_vote_operator` | `hr_rfid_vertical_elections.model_voting_vote` | `hr_rfid_vertical_elections.group_operator` | ✓ |  |  |  |

| `hr_rfid_vertical_elections.access_voting_display_operator` | `hr_rfid_vertical_elections.model_voting_display` | `hr_rfid_vertical_elections.group_operator` | ✓ |  |  |  |

| `hr_rfid_vertical_elections.access_door_operator` | `hr_rfid.model_hr_rfid_door` | `hr_rfid_vertical_elections.group_operator` | ✓ |  |  |  |


### Record rules (ir.rule)

- **`voting_display_multi_company_rule`** on `model_voting_display` - perms=`RWCD`, groups=`global`, domain=`['|', ('company_id', '=', False), ('company_id', 'in', company_ids)]`
- **`voting_item_multi_company_rule`** on `model_voting_item` - perms=`RWCD`, groups=`global`, domain=`['|', ('company_id', '=', False), ('company_id', 'in', company_ids)]`
- **`voting_participants_multi_company_rule`** on `model_voting_participants` - perms=`RWCD`, groups=`global`, domain=`['|', ('company_id', '=', False), ('company_id', 'in', company_ids)]`
- **`voting_session_multi_company_rule`** on `model_voting_session` - perms=`RWCD`, groups=`global`, domain=`['|', ('company_id', '=', False), ('company_id', 'in', company_ids)]`
- **`voting_vote_multi_company_rule`** on `model_voting_vote` - perms=`RWCD`, groups=`global`, domain=`['|', ('voting_session_id.company_id', '=', False), ('voting_session_id.company_id', 'in', company_ids)]`


## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `voting.vote`: 7 record(s)
- `ir.actions.act_window`: 5 record(s)
- `onboarding.onboarding.step`: 4 record(s)
- `voting.item`: 2 record(s)
- `voting.session`: 2 record(s)
- `onboarding.onboarding`: 1 record(s)
- `voting.display`: 1 record(s)
- `voting.participants`: 1 record(s)
- `ir.actions.report`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**OWL components**: `DisplayTime`, `DisplayView`, `SessionRemainingTime`, `SessionVoteResult`


**JS files** (6): `static/src/display/display_time.js`, `static/src/display/display_view/display_view.js`, `static/src/display/final_vote.js`, `static/src/display/session_remaining_time.js`, `static/src/display/session_vote_result.js`, `static/src/display/useInterval.js`


**SCSS files** (3): `static/src/display/bootstrap_overridden.scss`, `static/src/display/main.scss`, `static/src/display/primary_variables.scss`


**QWeb templates** (1): `static/src/display/display_view/display_view.xml`


**QWeb templates in XML data, rendered by the server** (3): `voting_display`, `report_voting`, `report_voting_session`


**Asset bundles extended in the manifest**: `hr_rfid_vertical_elections.assets_display`, `web.assets_unit_tests` (tests only), `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (7): `static/tests/display_time.test.js`, `static/tests/display_view.test.js`, `static/tests/session_remaining_time.test.js`, `static/tests/session_vote_result.test.js`, `static/tests/tours/create_display_tour.js`, `static/tests/tours/session_lifecycle_tour.js`, `static/tests/tours/votes_of_today_tour.js`



## Diagrams & Screenshots <a id='images'></a>
Visual assets shipped with the module.

<figure id='fig-static-description-icon-png'>

![Icon](static/description/icon.png)

<figcaption>Icon</figcaption>
</figure>

> Tags: `icon`

<figure id='fig-static-description-icon-svg'>

![Icon](static/description/icon.svg)

<figcaption>Icon</figcaption>
</figure>

> Tags: `icon`


## FAQ & Troubleshooting <a id='faq'></a>

### Curated (docs/faq.md)

##### The setup checklist (onboarding banner)

The banner is NOT a view class of this module. It is attached by putting the
onboarding's `route_name` in the CONTEXT of the action:

```xml
<field name="context">{'onboarding_route_name': 'hr_rfid_vertical_elections_setup'}</field>
```

on ``vote_session_action` (Vote Session, kanban/calendar/list/form)` (`views/vote_session_views.xml`). That is the whole integration on this side.

Everything else lives in `hr_rfid`: the `OnboardingBanner` OWL component, the
extension of the stock `web.ListView` / `web.KanbanView` templates, and the two
server methods `onboarding.onboarding.get_onboarding_panel_html(route_name)` /
`close_onboarding_panel(route_name)` - which render and close core's own
`onboarding.onboarding_panel` template, so the banner is identical to Odoo's
native one and translated server-side.

**Do not go back to `js_class`.** It was one until August 2026, and a view
carries exactly ONE `js_class`: `hr_rfid_refresh_views` (auto_install, so on
nearly every database) writes its own over the view it inherits, and the banner
component was then never created at all - no error, no request, no banner, with
the server side rendering perfectly the whole time. Keying on the action context
removes the conflict: the view can carry any `js_class` and still show the
banner.

This module's own part is `models/onboarding_onboarding.py`:
`_prepare_rendering_values` auto-completes its four steps (a `voting.display`, a `voting.participants`, a `voting.item` and a `voting.session` exist) for the CURRENT company
before delegating to core, and `action_close_panel_voting_setup` is the close action named on the
onboarding record. Nothing here has to know how the banner is drawn.
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (8)

#### Fix: fix(demo): showcase demo files must be noupdate=1 - production -u ...

Commit `54843cfc81` (2026-07-22): fix(demo): showcase demo files must be noupdate=1 - production -u re-wrote them

#### Fix: [FIX] ip_cam/elections: authenticate ANPR webhook & lock public ...

Commit `887641ab5a` (2026-06-12): [FIX] ip_cam/elections: authenticate ANPR webhook & lock public vote-close

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [TOUR] hr_rfid_vertical_elections: 2 E2E tours + v19 kanban-box fix

Commit `272f6eadd0` (2026-05-14): [TOUR] hr_rfid_vertical_elections: 2 E2E tours + v19 kanban-box fix

#### Fix: [FIX] hr_rfid_vertical_elections: fix two production controller ...

Commit `c3bc7efe82` (2026-05-03): [FIX] hr_rfid_vertical_elections: fix two production controller bugs + HttpCase

#### Fix: [FIX] hr_rfid_vertical_elections: v19 RPC, English source, cleanup ...

Commit `12db09570b` (2026-05-01): [FIX] hr_rfid_vertical_elections: v19 RPC, English source, cleanup, tests

#### Fix: [MIG] all: Migrate hardware routes to Odoo 19 Json2Dispatcher

Commit `57aba8363e` (2026-03-19): [MIG] all: Migrate hardware routes to Odoo 19 Json2Dispatcher

#### Fix: fix license

Commit `6e49a3ef0c` (2024-09-09): fix license


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid_vertical_elections`
- Source digest: `sha256:52779af98439a0f52e25a1c9c26ea760ad866033b47c69fb6873678504b187ae`
- Generated at: `2027-01-01T17:34:25+00:00`
- Generator: `polimex_module_knowledge`

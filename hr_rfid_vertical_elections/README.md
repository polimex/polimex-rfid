# RFID Elections

Open voting with cards at RFID terminals, with the result on a screen in the hall.

## What it is for

A board, a council or a general meeting votes on one question at a time. Every
participant taps a card on a terminal and answers **Yes**, **No** or **Abstain**.
The screen in the hall shows the name of the session, the time that has passed and
the votes as they come, and the outcome when the time is over.

The voting is **not secret**: each vote keeps who cast it, how and when.

## What it does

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

## What you need

- The module **HR RFID** with a controller whose readers have a keypad: the answer
  is the work code entered with the card.
- A screen with a web browser, for the hall. Optional.

## Setting it up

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

## Using it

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

## The setup checklist

Until voting is set up, a checklist appears above the voting sessions
(**Vote Session**): configure a display, define the participants list, add the
voting items, then open the first session. Each step opens the screen where it
is done, and ticks itself off as soon as the thing exists - there is nothing to
mark by hand.

Close it with the **X** (you are asked to confirm) and it is gone for good for
everybody in the company. It has no effect on anything else.

## Several companies

The displays, voting items, participants, voting sessions and votes of a company
are seen and changed only by users of that company. A vote belongs to the company
of its session. A record without a company is shared by all of them.

## When something is not right

- **The card opens nothing and no vote comes**: the card has no access to the
  terminal, or the controller is not connected. See the events in HR RFID.
- **The passage is there, the vote is not**: the person is not in the group, the
  terminal is not in it, the session was not open yet, the work code has no voting
  action, the session has nothing to vote for, or the person has voted already.
- **The screen says that the page is not found**: its address was replaced. Open it
  again from the display.

## License

AGPL-3. Author and maintainer: Polimex Dev Team, https://polimex.co

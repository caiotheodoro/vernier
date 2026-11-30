# Labelling sheet for the rater

This page is about the tool only. What counts as a hand, and what counts as handling an object,
is in the rubric you were given, and only there. If the rubric does not settle a frame, answer
as the rubric tells you to for unclear frames; do not ask anyone.

## Before you start

- You have read the rubric, all of it, and have it open or printed beside you.
- You have not looked at anyone else's answers for these frames, at any automated answer for
  them, or at anything written about this project's findings. If you have, say so now.
- Nobody has told you what answers are expected. There is no expected answer.
- You are alone at the screen. The person who set this up is not watching it.

## What happens

The person who set this up starts the program for you. Then, for each frame:

1. A picture opens in the image viewer. A line with the frame's id appears in the terminal.
2. The terminal asks five things, one at a time. Type the answer and press Enter.

   | prompt | what to type |
   |---|---|
   | `hands_visible (0/1/2):` | `0`, `1` or `2` |
   | `active manipulation (y/n):` | `y` or `n` |
   | `tags>` | tags from the list shown, separated by commas, or just Enter for none |
   | `difficulty (easy/medium/hard):` | one of the three words. Just Enter records `medium`, so type the word if you mean another |
   | `note (optional):` | anything you want to say about the frame, or just Enter |

3. After the note, the answer is saved and the next frame opens.
4. Close the picture window before you look at the next one, so you never answer for a frame from
   the previous picture.

If an answer is not one the program accepts, it asks again. If it asks for the first two again
after you answered both, it is telling you the two answers cannot both stand under the rubric;
read its message and answer both again.

## Things to know

- **An answer is final once the note is entered.** There is no going back. If you realise you
  mistyped, carry on, and at the end of the session tell the person who set this up that you
  mistyped and roughly when. Do not tell them what you meant to type.
- **Stopping.** Press Ctrl-C at any prompt. Everything already saved stays saved. The frame you
  were on comes back next time.
- **Breaks.** Take them when you want. The program times each frame, so stop with Ctrl-C
  instead of leaving a frame open.
- **Pace.** There is no target. Take the time each frame needs.
- **If a picture does not open**, or looks identical to the one before, or the program prints
  an error: stop with Ctrl-C and fetch the person who set this up. Do not try to fix it.
- **Do not open anything else on this machine** while labelling: no browser, no other files.
- **Do not discuss a frame** with anyone until you are told the whole study is finished.

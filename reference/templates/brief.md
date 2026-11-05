<!-- Daily brief template for /secretary:review. One line per item, nothing longer. Cap: 250 words in total.
     The task sections (Today, This week, Next 14 days, Hygiene) are the output of brief_data.py, pasted as it is,
     with its counts. The log sections (Changed, Needs you) are one line per item and carry no counts.
     Remove every comment line from the output. Item line form:
     - <title> · <KEY> · <due> [· <effort>] [· <source>]
     Write "none" under a heading with no items. Keep the headings and their order. -->

# Brief: <Weekday DD.MM.YYYY>

## Today (<n>)

<!-- brief_data.py output, pasted. -->

## This week (<n>)

<!-- brief_data.py output, pasted. -->

## Changed since last brief

- <what changed> · <KEY>

## Needs you

- <unfiled file, pending file op, open question, or open run, with the command to run>

## Next 14 days (<n>)

<!-- brief_data.py output, pasted: Submit, Attend, Register and Take tickets. -->

## Hygiene

<!-- brief_data.py output, pasted: tasks without a key and stale priorities. -->

## README nudge

<!-- Only when a nudge is due (the last one is more than 7 days ago, or none). One line per unit with unknown fields. Otherwise write "none". -->

- <UNIT>: <Group work, Submission> unknown. Run /secretary:intro <UNIT>.

nudged: <YYYY-MM-DD>
<!-- The nudged line is the last line of every brief. Copy the date of the last README nudge: today when this brief showed one, otherwise the date from the previous brief. -->

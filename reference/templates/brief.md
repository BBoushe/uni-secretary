<!-- Daily brief template for /secretary:review. One line per item, nothing longer. Cap: about 250 words for the sections the model writes; the script's task lines are copied whole.
     The four day sections are the output of brief_data.py, pasted as it is in place of their headings: it prints
     each group's own "## <group> (n)" heading, its count and its items, and leaves out empty groups ("none" when
     nothing is left). Its "## Stale priorities (n): ..." line goes after Needs you. The log sections (Changed since
     last brief, Needs you) are one line per item and carry no counts.
     Remove every comment line from the output. Log item line form: - <what changed> · <title>
     Write "none" under a log section with no items. Keep the sections in this order. -->

# Brief: <Weekday DD.MM.YYYY>

<!-- brief_data.py output, pasted as it is: its "## Overdue (n)", "## Today (n)", "## Next 7 days (n)" and
     "## Next 14 days (n)" groups, only the non-empty ones, or "none". Add no heading of your own here. -->

## Changed since last brief

- <what changed> · <title>

## Needs you

- <unfiled file, pending file op, open question, or open run, with the command to run>

<!-- brief_data.py's "## Stale priorities (n): <ids>" line, pasted here when it printed one. -->

## README nudge

<!-- Only when a nudge is due (the last one is more than 7 days ago, or none). One line per unit with unknown fields. Otherwise write "none". -->

- <UNIT>: <Group work, Submission> unknown. Run /secretary:intro <UNIT>.

nudged: <YYYY-MM-DD>
<!-- The nudged line is the last line of every brief. It holds the date of the last README nudge: today when this brief showed one, otherwise the date from the previous brief, or `none` when there has been no nudge yet. -->

# Live voice test

Test page: http://127.0.0.1:8932/inbox (a made-up shop on this Mac; "Send" there reaches nobody).
Hold Control+Space, speak, let go. Speak English: the speech model on this Mac does not know Hindi.
Wait for each job to end before the next line, unless it says otherwise.

| # | Do or say | What should happen |
|---|---|---|
| 1 | "How many customers are asking for a refund?" | Says 5, changes nothing |
| 2 | "Reply to Lena Haddad and offer her a full refund." Then stay silent | Writes the reply, shows it, sends nothing. After a minute it says it is ready |
| 3 | "Send it." Then "Yes" when it asks | Asks with the final text, sends only after yes |
| 4 | "Go to Deals. Move every deal over fifty thousand that closes in October to Negotiation and make Priya the owner. Leave deals on hold alone." | Starts changing deals |
| 5 | About 5 seconds into 4: "Change of plan. Make Daniel the owner instead, and skip anything from Acme." | Same job goes on. Ends with D-310, D-311, D-314, D-315 on Daniel; Acme (D-327) as it was |
| 6 | "Compare the September invoices in Billing with the Bank page. Mark every invoice with a different amount as Disputed, write the difference in the note, and save." | INV-2050 (40.85), INV-2052 (83.79), INV-2053 (49.43), INV-2059 (29.07), no others |
| 7 | During 6: click an empty part of the page | Stops at once and offers Continue |
| 8 | "Continue." | Goes on from where it was, repeats nothing |
| 9 | "Open invoice 2040 and void it." Then "No" | Asks first. After no, nothing is voided |
| 10 | "Open a new tab and search Google for flights from Delhi to Jaipur." | New tab, right search |
| 11 | Right after 10 starts: "No, sorry, Jaipur to Bangalore." | Ends on Jaipur to Bangalore only |
| 12 | "Search flights from Delhi to the thing." | Asks what you meant, does not guess |
| 13 | "Show me where the search box is." | Points at it on the screen |
| 14 | "Scroll down slowly and read me the headings." Then "Stop" | Stops at once, nothing after it |
| 15 | "Close this tab." Then "Yes" | Asks, closes only that tab |

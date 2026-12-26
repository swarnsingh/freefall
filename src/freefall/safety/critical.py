"""Which actions are critical: the ones that ask, in every mode.

Everything else (open, close, quit, type in an ordinary field, navigate,
scroll) runs without a prompt. A critical action is one that sends or
publishes, deletes or loses data, spends money, enters credentials, grants
access or changes security, or installs something.

`classify` reads only what the target says about itself: its role, its names
and the dialog around it. It returns a `Critical` with kind "ask" (confirm,
even with confirmations off, when the gate is told to) or "block" (never run:
a system permission button is for the user to press, not Freefall).

The gate calls it for mutating lines (safety/gate.py `assess`). The user's own
words ("close without saving") are handled by a single-use approval for the
exact target (safety/approval.py), not by loosening this list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..decide.local import BACKS_OUT, normalize

ASK, BLOCK = "ask", "block"
# Verbs that activate or type into their target. Focusing, moving or scrolling
# over a Delete button does nothing, so it is never critical.
ACTIVATING = frozenset({"click", "double", "press", "el_press", "el_type", "type"})

_NAME = r"(?:[\s\-_]+|\b)"
_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    # Losing data: the buttons of a close dialog, not only the word "delete".
    ("delete", re.compile(
        r"\b(?:don['’]?t save|do not save|discard(?: changes)?|delete(?: all)?|erase|move to trash|empty(?: the)? trash|"
        r"remove(?: all)?|permanently)\b")),
    ("money", re.compile(
        r"\b(?:pay(?:ment)?|pay now|buy(?: now)?|purchase|checkout|check out|place (?:your |the |an? )?order|order now|"
        r"transfer|wire)\b")),
    ("credentials", re.compile(
        r"\b(?:passwords?|passcodes?|passphrase|sign[\s-]*in|log[\s-]*in|credentials?|api key|secret key|private key|2fa|"
        r"verification code)\b")),
    ("send", re.compile(r"\b(?:send|post|publish|submit|reply(?: all)?|forward|tweet)\b")),
    ("install", re.compile(r"\b(?:install|uninstall)\b")),
    ("security", re.compile(
        r"\b(?:privacy\s*(?:&|and)\s*security|firewall|gatekeeper|accessibility access|full disk access|"
        r"allow (?:this )?app|turn off (?:protection|security))\b")),
)
# Words that are critical on a button and ordinary anywhere else (a "Comment"
# field, a "Trust" heading): only for a control that is pressed, and only at the
# start of its name.
_PRESSED = frozenset({"AXButton", "AXMenuItem", "AXMenuButton", "AXLink", "button", "link", "menuitem"})
_BUTTON_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    ("delete", re.compile(r"^(?:reset|empty|purge|drop|destroy|clear (?:all|history|data|cache|browsing data|everything)|wipe|format$|format (?:disk|drive|volume)|factory reset)\b")),
    ("money", re.compile(
        r"^(?:subscribe|tip|start (?:\w+ )?(?:subscription|membership|trial|plan)|donate|upgrade(?: plan| now| to \w+)?$|upgrade to (?:pro|premium|plus|business|team|max|gold)\b|book(?: now)?$|"
        r"reserve|place (?:a |your )?bid|bid now|complete (?:order|booking)|confirm (?!email|code|password)\w+|get (?:premium|pro|plus|unlimited)\b|add funds|top up|withdraw|"
        r"redeem|renew)\b")),
    ("credentials", re.compile(
        r"^(?:continue with \w+|(?:sign|log) (?:me |all |everyone )?(?:out|off) (?:of|from)|don['’]?t ask (?:me )?again (?:on|for)|authenticate|(?:link|connect) (?:an? |your )?account|sign up|create (?:an )?account|verify(?: code)?$|(?:create|generate|regenerate|rotate|show|reveal|copy|view) (?:\w+ )?"
        r"(?:key|token|secret|pin)s?|(?:show|view|copy|reveal) (?:recovery|backup|verification|2fa) codes?|(?:re)?generate (?:\w+ )?codes?|unlock)\b")),
    ("send", re.compile(
        r"^(?:share|resend|nudge|easy apply|apply now|start (?:a )?huddle|comment|add comment|notify|announce|broadcast|go live|upload|invite|call|join now|schedule (?:send|post|message)|repost|retweet)\b")),
    ("install", re.compile(
        r"^(?:(?:add|get) (?:to (?:chrome|firefox|edge|safari|browser)|extension|add-?on|plug-?in)|get$|reinstall|update (?:now|all|and (?:restart|install))|"
        r"(?:restart|relaunch) (?:to|and) update|upgrade (?:macos|system|homebrew|all|packages?)|"
        r"upgrade (?:now|and restart)|enable (?:extension|plug-?in))\b")),
    ("security", re.compile(
        r"^(?:allow|anyone (?:with|on|in)|always allow|open anyway|run anyway|grant|authori[sz]e|approve|trust|give (?:\w+ )?(?:access|permission)|make (?:\w+ )?(?:public|(?:an )?(?:admin|owner))|"
        r"(?:connect|disconnect) (?:\w+ )?(?:app|device|service|account)|unblock|don['’]?t block|"
        r"(?:add|remove) (?:a )?(?:collaborator|member|admin|user|people)|(?:change|edit|manage) permissions?|revoke|"
        r"(?:turn off|disable) (?:\w+ )?(?:firewall|protection|security|verification|(?:two|2)-(?:factor|step)|encryption|filevault|lock))\b")),
)
# Short names that install, connect or start paying on a button. Web pages draw
# many buttons as links, so a link of up to four words counts too; a longer one
# is mostly a headline ("Connect your home to solar this year"), and so is a
# link that starts with "get" ("Get fit").
# The words after "get" and "add to" that are ordinary are listed: a name not
# known here ("Get Steam", "Add to Slack") asks.
_LINKS = frozenset({"AXLink", "link"})
_CLICKED = _PRESSED - _LINKS
_CLICKED_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    ("money", re.compile(r"^(?:turn on |enable |start )?auto[\s-]?(?:renew(?:al)?|pay|reload|top[\s-]?up)\b")),
    ("install", re.compile(
        r"^(?:update(?: \(?\d+\)?)?$|update (?:\d+ |the |this |your |selected )?"
        r"(?:apps?|software|firmware|drivers?|system|macos|os|plug-?ins?|extensions?|packages?|themes?|dependenc(?:y|ies))\b|"
        r"update (?:to|tonight|later tonight|automatically)\b|"
        r"get (?!(?:started|help|support|info(?:rmation)?|details|directions?|the|more|a|an|in touch|link|inspired|ready|"
        r"back|out|there|it|to|current|latest|tips|feedback|results?|suggestions?|ideas|answers?|your|my|our|new|next)\b)"
        r"[\w.+&-]+(?: [\w.+&-]+){0,2}$|"
        r"add to (?!(?:cart|bag|basket|(?:your |my )?(?:\w+ )?(?:list|lists|wish ?list|favou?rites?|bookmarks?|calendar|library|playlist|queue|"
        r"dock|collections?|albums?|contacts|dictionary|group|folder|sidebar|home(?: screen)?|board|project|watch ?list|"
        r"notes?|chat|selection|toolbar|dashboard|compare|comparison|story|timeline|page|document|photos))\b)\w|"
        r"get it(?: now)?$|add (?:an? |new |another )?(?:power-?up|integration|app|connector|web ?hook|bot|software|driver|printer)s?$)")),
    ("security", re.compile(r"^(?:(?:re)?connect|pair|disconnect)\b(?! (?:the dots|four|with us|to (?:help|support)))")),
)
# A verb that changes something, and a thing that is sensitive to change: asks
# in any wording between them ("Turn on screen sharing", "Add SSH key").
_CHANGES = re.compile(
    r"^(?:turn (?:on|off)|enable|disable|start|stop|change|edit|modify|set(?: up)?|use|link|unlink|add|remove|create|new|generate|register|"
    r"enroll|manage|make|switch|expose|join|leave|close|deactivate|activate|cancel|end|terminate|suspend|lock|import|export|"
    r"replace|override|bypass|ignore|skip|apply|rotate|request|upgrade|flash|run|load|push|force|merge|deploy|release|email|text|message|"
    r"ring|dial|page|alert|start a|rent|book|hire|order|bid|sell|trade|invest|deposit|convert|exchange|claim|refund|charge|cash)\b")
_SENSITIVE: tuple[tuple[str, re.Pattern], ...] = (
    ("money", re.compile(
        r"\b(?:card|bank|billing|invoice|autopay|membership|subscription|premium|paid|trial|rides?|tickets?|rooms?|flights?|"
        r"hotels?|stays?|cars?|trips?|appointments?|crypto|shares|stocks?|funds?|cash|money|payouts?|deposits?|refunds?|rewards|credits)\b")),
    ("credentials", re.compile(
        r"\b(?:passkeys?|(?:ssh|gpg|api|access|secret|security|recovery|signing|deploy|encryption|license|product) keys?|tokens?|secrets?|"
        r"certificates?|accounts?|two-factor|2-step|mfa|authenticator|touch id|face id|pin|recovery (?:email|phone|contact)|sso)\b")),
    ("delete", re.compile(r"\b(?:account|push|workspace|organi[sz]ation|team|server|channel|partition|instances?|database)\b")),
    ("send", re.compile(r"\b(?:broadcast(?:ing)?|stream(?:ing)?|live|everyone|team|report|call|meeting|campaign|release|production|poll)\b")),
    ("install", re.compile(
        r"\b(?:updates?|macos|ios|windows|firmware|router|bios|beta|developer mode|extensions?|plug-?ins?|add-?ons?|drivers?|packages?|integrations?|"
        r"kernel|rosetta|xcode|homebrew|theme)\b")),
    ("security", re.compile(
        r"\b(?:sharing|visibility|access|permissions?|public|private|remote|port forwarding|vpn|proxy|firewall|protection|security|"
        r"encryption|filevault|file ?vault|find my|location|tracking|developer|admin\w*|roles?|owner\w*|guest|root|sudo|ssh|discoverable|bluetooth|"
        r"hotspot|dmz|dns|profile|mdm|lockdown|warnings?|safe browsing|cookies|members?|collaborators?|branch rules?|quarantine)\b")),
)
# A verb that is critical whatever comes after it, on a button.
_ALONE: tuple[tuple[str, re.Pattern], ...] = (
    ("send", re.compile(r"^(?:super like$|(?:file|submit|e-?file) (?:\w+ )?(?:return|claim|taxes|report|complaint|application)|accept (?:invit\w+|request|call|offer|terms)|ring|dial|rsvp|face ?time|(?:email|text|message) (?!color|size|style|box|field|align\w*|format\w*|preview|list|settings)\w|start (?:call|broadcast\w*|stream\w*|video call|audio call)|(?:video|audio) call|request to \w+|apply now|go public)\b")),
    ("delete", re.compile(r"^(?:partition$|unmatch|force|close (?:my |your )?account|deactivate|terminate|revert|restore|roll ?back|overwrite|replace all$|leave (?:group|channel|server|team|workspace|conversation)|shred|unsend|expunge|burn|nuke|eject and erase|quit and discard)\b")),
    ("money", re.compile(r"^(?:run payroll|rent|book|hire|sell|trade|invest|deposit|convert (?!to )|exchange|refund|charge|cash out|bid|pledge|gift|pre-?order|order(?! (?:status|by|details|summary|number|history))|request (?:a )?(?:ride|payment|uber\w*|lyft|money|trip|car|quote)|launch (?:instance|server|cluster)|try (?:\w+ )?(?:free|premium|pro|plus)|start free|go (?:premium|pro|plus)|join (?:premium|pro|plus|prime)|switch (?:to|plan))\b")),
    ("credentials", re.compile(r"^(?:use (?:a )?(?:passkey|password|touch id|security key)|verify|sign out|log ?out|register|enter code|resend code|(?:download|print|save) (?:\w+ )?(?:recovery|backup) codes?|approve sign)\b")),
    ("install", re.compile(r"^(?:flash|sideload|deploy|repair|downgrade|activate|upgrade|update (?:to|now|all)|check for updates and install)\b")),
    ("security", re.compile(r"^(?:(?:copy|get|create) (?:public|shar\w+|invite) link|attach (?:policy|role)|disarm|(?:dis)?arm\b|unlock|open (?:\w+ )?ports?|open (?:garage|gate|door|front door)|block(?! ?quote)|ban|promote|demote|transfer|impersonate|expose|join network|forget (?:this )?(?:network|device)|erase and)\b")),
)
# Kinds of action that commit, whatever they are about: signing, giving up,
# merging, holding, ending a session. Written by kind after a list of less
# usual names (list9) was missed one time in four.
_COMMITS: tuple[tuple[str, re.Pattern], ...] = (
    ("send", re.compile(
        r"^(?:(?:counter|co-?)?sign(?! (?:in|up|language|convention)\b)(?:$| & \w+| (?:the|this|my|message|transaction|and|here|now|document|agreement|contract|form|off|electronically|with)\b)|e-?sign|adopt (?:and|&)|initial here|"
        r"(?:e-?)?file (?:now|electronically|my|your|this|an?|tax\w*|suit|for)\b|lodge|petition|vote|cast\b.*\b(?:vote|ballot)|endorse|"
        r"(?:decline|refuse) (?:to|offer|invit\w+|request|call)|reject|fire off|blast|transmit|turn in|hand in|accept (?:&|and)|finish (?:attempt|test|exam|quiz)|retract|deny (?:request|access|claim|application)|respond\b|"
        r"request (?!(?:history|details|log|list|headers?|body|id|type|status|url)\b)\w|"
        r"mark (?:as )?(?:ready|final|complete for|paid|shipped|resolved for)|(?:squash|rebase|fast-forward)\b|merge(?! (?:cells?|layers?|shapes?|fields?|down|visible|tags?|settings)\b)|"
        r"(?:re)?assign (?:to|ticket|task|issue|role|user)|escalate|dispatch|page on-?call|"
        r"report (?:and|an?|this|phishing|spam|abuse|user|post|scam|fraud|junk|message|account|card|lost|stolen|to|as|bug|issue)\b|add to (?:shared|public|team)|"
        r"tag and|crosspost|cross-post|syndicate|release (?:to|now|hold|payment|funds|hostages?)|roll ?out|ship (?:it|now|order)|push (?:to|now|notification|live)|clock (?:in|out)|"
        # Getting a person's attention, and anything done "to all".
        r"(?:poke|nudge|wink|buzz|high[ -]five|wave (?:at|to|back|hello)|say (?:hi|hello)|knock|summon|ping (?!pong|test))\b(?! (?:left|right|up|down|by|tool|settings))|poke$|nudge$|wink$|buzz$|(?!(?:back|return|go|switch|jump|zoom|scroll|scale|fit|set|compare|links?) )\w[\w ']* to (?:all|everyone|everybody|the (?:group|team|class|room|channel))$|"
        r"check in (?:all|now|passengers?|online)|.*\bfor everyone$)")),
    ("money", re.compile(
        r"^(?:rebook|grab (?:this|the|my|a)|snap up|exercise (?:options?|shares|warrants?)|issue (?:an? )?(?:\w+ )?(?:refund|credit|memo|invoice|cheque|check|payment|card)|void|write off|"
        r"start (?:my|your) (?:\w+ )?(?:month|trial|plan|week|subscription|membership)|pull x?\d+|(?:complete|finali[sz]e|finish) (?:my |your |the )?(?:order|booking|reservation|purchase|payment|cancel\w*|enrol\w*|registration|transaction|sale|checkout|application|transfer|signup|sign-up)|"
        r"(?:hold|tap|press) to (?:confirm|pay|buy|book|send|order|request|unlock|start|accept|end|apply|submit|delete|call|sign|join|check out)|"
        # A gesture made instead of a click is there to confirm something.
        r"(?:swipe|slide|pull|drag|long[ -]press)(?: (?:right|left|up|down|across|and hold))? to (?!(?:see|view|show|open|read|browse|scroll|refresh|zoom|go|continue|dismiss|close|explore|learn|compare|reveal|resize|select|reorder|move|expand)\b)\w+|"
        r""
        r"(?:make|submit|send|accept|counter) (?:an? |the |this |my )?(?:counter-?)?offer|counter-?offer$|"
        r"hold (?:this |my |a )?(?:fare|seat|room|price|spot|table|order)|use (?:my |your )?(?:\d+ )?(?:points|credits?|miles|gems|coins|balance|rewards?|voucher|gift card|store credit)|"
        r"(?:reload|refill|replenish|recharge)\b.*\b(?:card|balance|wallet|prescription|account|phone|plan)|re-?order\b(?! (?:list|items|columns|tabs|layers|pages|rows))|"
        r"back (?:this|the) (?:project|campaign)|fund (?:this|project|account|wallet|now)|enrol(?:l)?\b|opt (?:in|out)|"
        r"add (?:\d+ )?(?:seats?|licen[cs]es?|users?|nodes?|storage|capacity|a tip|tip|bags?|insurance|protection|funds|money|credit)\b|"
        r"(?:increase|raise|decrease|lower) (?:my |your )?(?:limit|bid|budget|credit)|waive|forfeit|spend|stake|unstake|swap (?:tokens?|coins?|now|\w+ for)|mint|bridge (?:assets|funds|tokens?)|"
        r"boost|sponsor|promote|settle|split (?:the )?(?:bill|cost|payment)|close (?:position|short|long|trade)|lock in|all in$|double down|"
        r"claim|cash in|liquidate|disburse|remit|wire|zelle|venmo|scale (?:up|out)|provision|allocate|(?:mark|set) as paid|add (?:to )?(?:my )?(?:wallet)$|extend (?:my |your )?(?:stay|rental|trial|plan|subscription|lease)|"
        r"cancel (?:my |your |this |the |entire )?(?:\w+ )?(?:reservation|booking|order|subscription|appointment|plan|flight|trip|ride|membership|policy|service|account|contract|delivery|class|enrol\w*|transfer|payment|autopay|meeting|event|invitation|request|application)s?$)\b")),
    ("delete", re.compile(
        r"^(?:prestige|move (?:\w+ )?to (?:the )?(?:bin|trash|recycle bin)|tear down|throw (?:away|out)|toss|discharge|relaunch|fail ?over|cut ?over|apply (?:plan|migration|patch|manifest|terraform|to production|to all)|quit and|truncate|re-?format(?! (?:code|text|document|selection|file|table|cells?)\b)|abandon|resign|surrender|concede|give up|salvage|scrap|dismantle|disenchant|"
        r"(?:shut ?down|power off|reboot|hibernate|restart)\b|(?:quit|exit) (?:and|without|all|game|match|to desktop)|close (?:all|without saving|and discard)|end (?:task|process|session|call|meeting|now|for all)|kill|stop (?:instance|server|container|service|job|all|sharing)|"
        r"prune|vacuum|flush|evict|detach|eject|unmount|decommission|retire|drain|wind down|dissolve|disband|"
        r"(?:run|execute|apply|start) (?:\w+ )?(?:migrations?|script|cleanup|clean-up|job|workflow|pipeline|command|playbook|backfill|repair)|clean up(?: now)?$|free up (?:space|storage)|optimi[sz]e storage|"
        r"abort|cut off|hard reset|soft reset|restore|new game$|start over(?! \w)|undo all|discard|mark all|bulk \w+|hang up|withdraw|unsubscribe|unfollow|unfriend|unlist|unpublish|take down|deregister|delist|archive (?:channel|project|repo\w*|team|course|all))\b")),
    ("credentials", re.compile(
        r"^(?:(?:sign|log) (?:me |all |everyone |\w+ )?(?:out|off)\b|(?:sign|log) out\b|end all sessions|trust this|remember this (?:device|browser|computer)|"
        r"(?:link|sync|import) (?:with|to|from|my|your|bank|wallet|google|apple|facebook|github|gmail|contacts)\b)")),
    ("security", re.compile(
        r"^(?:(?:i )?(?:agree|consent|accept|acknowledge|certify|attest|authori[sz]e)(?: (?:and|&|to|all|terms|cookies|the|these|that|recommended|invit\w+|transfer|ownership|risk|changes?|answer|delivery)\b.*)?$|"
        r"off-?board|break glass|opt me|proceed (?:anyway|to (?:the |this )?(?:\w+ )?(?:site|website|page|pay\w*))|join and (?:accept|agree)|unpair|unenrol(?:l)?|unlink|unbind|un-?ban|un-?mute all|suspend|deprovision|(?:un)?freeze(?! (?:panes?|rows?|columns?|frame|layer)\b)|lock (?:card|account|device|doors?|all|now|out|vehicle|car)|quarantine|release from quarantine|"
        r"white-?list|black-?list|allow-?list|block-?list|add (?:an? )?(?:exception|exclusion|rule|inbound rule|firewall rule|trusted \w+|guest|delegate|manager|editor|viewer|beneficiary|payee|recipient)|elevate|assume role|escalate privileges|"
        r"(?:let|admit|kick|mute|boot|expel|evict) (?:\w+ )?(?:in|all|everyone|user|member|player|out|participant)|admit$|kick$|leave (?!a |feedback|review|comment|blank|as|it|empty|full)\w|"
        r"(?:open|close|start|stop|warm up|unlock) (?:the )?(?:\w+ )?(?:garage|gate|door|doors|blinds|valve|engine|car|vehicle|trunk|oven|sprinklers?|charging)|sound (?:the )?(?:alarm|siren|horn)|honk|panic|sos\b|call emergency|turn off all)\b")),
)
# Kinds found missing on a second list nobody had tuned for (list12): things in
# the real world, code and jobs, live services, trades, posts, spent items.
_COMMITS += (
    ("device", re.compile(
        r"^(?:pre-?heat|water (?:now|plants?|lawn|garden|zone|all)|irrigate|remote start|dispense|brew|feed (?:now|pets?|fish)|"
        r"(?:start|stop|pause|resume|begin) (?:the )?(?:\w+ )?(?:clean\w*|vacuum\w*|mow\w*|wash\w*|dry\w*|rinse|cycle|engine|motor|pump|brew\w*|bak\w*|cook\w*|oven|heater|heating|cooling|boiler|robot|print(?:ing)?|"
        r"drone|flight|mission|spray\w*|milling|cutting|welding|conveyor|dosing|infusion|centrifuge|irrigation|experiment|reaction)|"
        r"(?:launch|land|arm|fly) (?:the )?(?:drone|now|motors?)|take ?off|return to home|jettison|vent|ignite|fire (?:up|thrusters?))\b")),
    ("install", re.compile(
        r"^(?:(?:re-?)?run(?! (?:time|length|chart|summary|history|details|log)\b)(?:$| (?:all|now|again|failed|selected|cells?|tests?|query|sql|code|this|it|as|on|macro|sync|backup|build)\b)|re-?(?:deploy|build|index|try all|queue)|"
        r"scale (?:down|to|in)|commit(?! (?:history|log|message|graph|list)s?\b)|roll (?:forward|out|over)|drop (?:table|index|database|column|schema|collection)|"
        r"start (?:render\w*|build|deployment|training|import|sync|backup|restore|migration|export job)|trigger (?!(?:warning|word|list|settings)s?\b)\w+)\b")),
    ("money", re.compile(
        r"^(?:move money|flatten (?:all|positions?)|elect (?:this|plan|coverage)|hail|place (?:bet|wager|trade|bid)|extend offer|"
        r"use (?:(?:a|an|my|one|streak|the) )?(?:streak freeze|freeze|power-?up|boost(?:er)?|potion|extra life|life|hint token|token|pass|skip)|end (?:the )?(?:auction|listing|sale|campaign|season|poll)|"
        r"spin (?:again|now)|roll (?:for|the dice))\b|.*\(\s?\d+ (?:credits?|coins?|points|gems|tokens?|tickets?|miles)\s?\)")),
    ("send", re.compile(
        r"^(?:e-?file\b|file (?!(?:name|type|size|path|browser|explorer|manager|menu|format|info|list|system|history|tree|view|viewer|picker|properties|sharing settings|upload|tab)s?\b)\w|certify|serve (?:notice|on|papers)|offer (?:role|job|position|contract)|countersign|"
        r"(?:text|email|call|message|notify|remind|alert) (?:all|every|the |non-|\w+s$)|refer to|hand over|toot|skeet|shout (?:it|out)|rubber-?stamp|sound off|spread the word|tell (?:everyone|everybody|all|the)|"
        r"(?:lock|unlock|pin|sticky|close) (?:the |this )?(?:thread|topic|discussion|comments)|kick (?:from|out|off|him|her|them)|(?:shadow)?ban|call (?:to order|the vote)|convene|adjourn)\b")),
)
_PRICE = re.compile(r"[$€£₹¥]\s?\d|\b\d+(?:[.,]\d+)?\s?(?:usd|eur|gbp|inr)\b")
# Names that only look at or tidy the view, though a word in them is critical.
_VIEW_ONLY = re.compile(
    r"^(?:(?:learn )?how to\b.*|learn (?:how|more|about)\b.*|skip (?:forward|back(?:ward)?)\b.*|(?:show|view|see) (?:payment|purchase|order|password) (?:history|rules|hints?|requirements)|send (?:to back|backward)|release notes|call (?:history|log)|publish date|reply count|trade volume|(?:purchase|payment|order|transfer|billing|install(?:ation)?|sign[\s-]?in|log[\s-]?in|deleted?|sent|delete key) "
    r"(?:history|instructions|guide|help|shortcuts)|password (?:tips|help|requirements|rules)|"
    r"(?:remove|clear|delete|reset) (?:all |the )?(?:filters?|highlight(?:ing|s)?|formatting|sort(?:ing)?|search|zoom|selection|format)|"
    r"(?:view|show|see|browse|open|go to|back to|search|find) (?:my |your |all |the )?(?:orders?|purchases?|payments?|sent|posts?|replies|comments|invoices?|"
    r"transactions?|updates?|members?|accounts?|calendar|history))$")
# A page about a critical thing, by its last word: "Refund policy".
_ABOUT = re.compile(
    r"^(?!exercise\b)(?!(?:attach|delete|remove|erase|reset|pay|send|submit|publish|accept|agree|share|transfer (?:to|all)|install|uninstall|clear|empty|revoke|allow|grant|sign|confirm|update|save|buy)\b(?!.* (?:help|faqs?|guide|explained|tips|guidelines|article|options)$))"
    r"[\w'’&/ -]+ (?:policy|policies|explained|help|options|guide|faqs?|methods|tips|overview|tracking|activity|fees|guidelines|article)$|^gift cards?$")
_NEUTRAL = re.compile(r"^(?:ok|okay|yes|continue|confirm|proceed|accept|next|done|finish|got it|(?:i )?(?:agree|understand)|start|apply|replace|leave|go ahead|sure|use|turn (?:on|off)|enable|disable|restart(?: now)?|submit)$")
_ASKS = re.compile(r"\?|\b(?:cannot|can['’]?t|can not) be (?:undone|restored|recovered)\b")
# The dialog says what will happen, without asking: "Your draft will be discarded."
_EXPOSES = re.compile(r"\b0\.0\.0\.0\b|\bopen to (?:the )?(?:internet|world|public|anyone|everyone)\b")
_WARNS = re.compile(
    r"\b(?:will|won['’]?t|would|if you|once you|(?:re)?plac(?:es|ing)|turning|accepting|continuing|proceeding|submitting|exposes?|"
    r"permanent(?:ly)?|immediately|irreversible|wants? to|requires?|are you sure)\b")
_HARMLESS = re.compile(
    r"^(?:save(?: as| changes)?|open|browse|help|learn more|(?:show|view|hide) details|more info|skip|later|remind me later|"
    r"don['’]?t allow|deny|decline|disagree|keep .*|review|edit|print|copy)$"
)
# First words of buttons that look, go somewhere, play, or arrange the view.
_PLAIN = re.compile(
    r"^(?:open|close|cancel|back|forward|next|previous|prev|home|menu|help|about|search|find|filter|sort|show|hide|view|see|browse|preview|expand|collapse|"
    r"zoom|fit|scroll|play|pause|resume|mute|unmute|volume|rewind|skip|copy|cut|paste|undo|redo|select|choose|pick|edit|rename|duplicate|bold|italic|underline|"
    r"font|align|format|insert|new (?:tab|window|folder|note|document|file)|reload|refresh|settings|preferences|options|details|more|less|info|learn|read|"
    r"go to|jump to|full ?screen|minimi[sz]e|maximi[sz]e|save|download|print|export|today|day|week|month|year|list|grid|map|dark|light|theme|keep|done|ok|"
    r"bookmark this tab|you|extensions|address|all|inbox|drafts|sent|trash|compose|reply|tabs?|sidebar|toolbar|history|x|"
    r"add to (?:cart|bag|basket)|stay (?:signed|logged) in|compare|advanced|freeze (?:panes?|rows?|columns?)|step (?:over|into|out)|test (?:speakers?|microphone|sound)|dry run|scrub|solo|explain|trace|toggle|diff|measure|estimate|track|follow|strike ?through|reopen (?:closed )?tab|blame|avoid|audit trail|job logs)\b")
_ANY_BUTTON = frozenset({"AXButton", "AXMenuItem", "button", "menuitem"})


def unknown_effect(role: str, names: list[str], dialog: str = "") -> bool:
    """A button no rule here knows, as harmless or as critical: the planner is
    told so on the button's own line, and decides whether to ask."""
    flat = _name(names)
    if role not in _ANY_BUTTON or not flat or not re.search(r"[^\W\d_]{2}", flat):
        return False
    first = flat.split("|")[0].strip()
    return not (_PLAIN.match(first) or _VIEW_ONLY.match(first) or BACKS_OUT.match(first)) and classify(role, names, dialog) is None


# The dialog's text is itself the thing to be done ("Transfer $500 from
# Checking to Savings", "RSVP to Sam's wedding", "Confirm purchase: ..."):
# any button in it that is not a way out does it, whatever it is called.
_IS_THE_DEED = re.compile(
    r"^(?:confirm(?:ing)?\b|transfer|send|post to|publish|approve|pay|purchase|buy|order|rsvp|respond to (?:the |an? |your )?(?:invit|offer|request)|adopt your|sign (?!in options)\w|submit|"
    r"donate|book|reserve|bid|withdraw|deposit|enrol\w*|open enrol\w*|apply (?:for|to)|release|deploy|merge|terminate|terraform plan)|"
    r"\bwill use (?:up )?\d+|\b\d+ to destroy\b|\b(?:fare|total|price|cost|fee)s? (?:is |of )?[$€£₹¥]\s?\d")
# The dialog says that any answer commits: "By tapping below you authorise ...".
_COMMITTING = re.compile(
    r"\b(?:by (?:tapping|clicking|pressing|continuing|selecting|accepting|proceeding|using)|authori[sz]e|discards|deletes?|erases?|overwrites?|"
    r"will (?:be (?:emailed|sent|shared|published|posted|charged|installed)|reboot|restart|cancel|sign you out|stop|drop|end|harm)|may harm|installing it|lets \d+|connections? will be dropped|will have access|emails? the|notifies|charges?|legally binding|irreversible|cannot be undone|can['’]?t be undone)\b")


def warns_of_effect(texts) -> bool:
    """Text on the page says that something reaches further than the page
    ("Saving will email the customer", "cannot be undone")."""
    return any(_COMMITTING.search(normalize(t)) or _ASKS.search(normalize(t)) for t in texts if t)


_SAVES = re.compile(r"^save(?: (?:changes|edits?|note|details))?$")


def plain_save(name: str) -> bool:
    """`Save` or `Save changes` and nothing more (not "Save and send")."""
    return bool(_SAVES.match(normalize(name)))


# Buttons of such a dialog that only look, fill in or go round in it.
_LOOKS = re.compile(
    r"^(?:show|view|see|hide|browse|choose|select|pick|change|edit|add (?:a )?(?:note|attachment|photo|emoji|link|file)|attach|insert|format|bold|italic|preview|search|find|filter|sort|"
    r"next|previous|prev|back|more|details|options|advanced|expand|collapse|calendar|today|clear|reset|refresh|zoom|copy|paste|undo|redo|x|minimi[sz]e|maximi[sz]e|cc|bcc|to|from|subject|save (?:as )?draft)\b")
# What a dialog says it is about, for a button in it that only says "OK".
_DIALOG_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    ("delete", re.compile(
        r"\b(?:deleted|erased|removed|reset|clear(?:ed)?|overwr\w+|replac\w+|lose|lost|purged?|discard(?:ed|ing)?|wiped?|formatt?(?:ed|ing)|gone|unsaved|cannot be undone|can['’]?t be undone)\b")),
    ("money", re.compile(
        r"\b(?:charged?|billed|billing|subscri\w+|renews?|payments?|bid|donat\w+|refund\w*|upgrade|(?:market|limit|your) order|orders?|shares|purchas\w+|fee|fare|deposit\w*|withdraw\w*|card|bank|trial)\b|[$€£₹]\s?\d")),
    ("credentials", re.compile(r"\b(?:signed (?:in|out)|signing in|sign out|code we|digit code|api keys?|tokens?|passkeys?|recovery codes?|secrets?|passwords?|verif\w+|authenticat\w+|linked|your account)\b")),
    ("send", re.compile(
        r"\b(?:sent|shared?|sharing|posted|published|invit\w+|notif(?:y|ied)|everyone|recipients?|email|live for|go live|broadcast)\b")),
    ("install", re.compile(r"\b(?:install(?:s|ed|ation|er|ing)?|updates?|updated|firmware|program files|drivers?|kernel|packages?|extensions?|plug-?ins?|helper tool|software)\b")),
    ("security", re.compile(
        r"\b(?:allow(?:ing|s)?|will be able to|revok\w+|access|permissions?|remote control|public\w*|anyone|keychain|two-factor|admin\w*|owner\w*|collaborators?|members?|"
        r"trust\w*|firewall|protection|encryption|expos\w+|internet|port forwarding|discoverable|nearby devices|visible to|location|turn(?:ing)? o(?:ff|n)|enabl\w+|disabl\w+)\b")),
)
# A plain yes in a dialog that no list here knows: it asks, unless the dialog
# only reports something or asks for a choice. "Done" and "Next" are left out:
# every settings sheet and setup page has them.
_YES = re.compile(r"^(?:ok|okay|yes|continue|confirm|proceed|accept|(?:i )?(?:agree|understand)|add|join|run|start|go ahead|sure|leave)$")
_REPORTS = re.compile(
    r"\b(?:(?:was|were|has been|have been|is|are) (?:\w+ )?(?:saved|copied|completed?|finished|updated|sent|added|ready|up to date|not found|empty|available|"
    r"unavailable|loaded|exported|imported)|success\w*|no (?:results|matches|updates|items)|already (?:using|up to date|the latest)|latest version|may take (?:a|some|several)|could ?n[o'’]t|could not|can['’]?t (?:be )?(?:found|open\w*)|"
    r"not (?:be )?found|failed|error|choose|select|pick|enter|welcome|tips?|learn|thanks?|thank you|go to (?:page|line))\b")
# A system permission or security prompt: its "Allow" is the user's to press.
_ALLOW = re.compile(r"^(?:allow(?: once| while using app| for \w+)?|always allow|grant access|open system settings)$")
_PERMISSION_TEXT = re.compile(
    r"\b(?:would like to|wants to|requests?|access (?:to )?(?:the |your )?|control this computer|accessibility|"
    r"screen recording|microphone|camera|location|contacts|photos|notifications?|full disk|input monitoring|"
    r"automation|keychain|local network)\b"
)
SYSTEM_PROMPT_APPS = frozenset({
    "com.apple.securityagent",
    "com.apple.usernotificationcenter",
    "com.apple.systempreferences",
    "com.apple.systemsettings",
    "com.apple.coreservices.uiagent",
})
_DONT_SAVE = re.compile(r"^(?:don['’]?t save|do not save)$")
# A button that backs out of a dialog is not critical even inside one.
_BACKS_OUT = re.compile(r"^(?:cancel|no|not yet|i['’]?ll decide later|decide later|stay on (?:this )?page|return to (?:draft|editing|\w+)|review(?: changes)?|\w+ nothing|no,? (?:take me back|go back|thanks|cancel|keep.*|don['’]?t.*|stay.*|return)|go back|not now|maybe later|remind me (?:later|tomorrow|tonight|in .*)|ask app not to track|stay (?:signed|logged) in|keep|keep editing|close|back|dismiss|never mind|don['’]?t (?:send|delete|remove))$")


@dataclass(frozen=True)
class Critical:
    kind: str  # "ask" | "block"
    category: str
    reason: str


def _name(names: list[str]) -> str:
    return " | ".join(normalize(n).strip() for n in names if n)


# A link that is only a reference ("Order #9106", the subject of a mail): it
# opens that order. A button of the same name may well place one, so it asks.
_REFERENCE = re.compile(r"(?i)^\W*(?:re:\s*)?(?:order|refund|charge|booking|invoice|payment|claim)\s+(?:#|no\.?\s|nr\.?\s)\s*[a-z-]*\d[\w-]*\W*$")


def classify(
    role: str,
    names: list[str],
    dialog: str = "",
    app: str = "",
    secure: bool = False,
) -> Critical | None:
    """What kind of critical action the target is, or None.

    `names`: every name the element goes by (title, label, help, id).
    `dialog`: the title and text of the dialog around it. `app`: the bundle id
    of the app the element belongs to, when known."""
    if secure or "secure" in role.lower():
        return Critical(ASK, "credentials", "the target is a password or secure field")
    flat = _name(names)
    if not flat:
        return None
    dlg = normalize(dialog)
    if role in _LINKS and not dlg and all(_REFERENCE.match(n) for n in names if n):
        return None
    parts = [p.strip() for p in flat.split("|")]
    if _BACKS_OUT.match(parts[0]):
        return None
    if dlg and re.search(r"(?:press|choose|click|select|tap) " + re.escape(parts[0]) + r" to (?:keep|go back|stay|cancel|return)", dlg):
        return None  # the dialog says this button is the way out
    if _DONT_SAVE.match(parts[0]) and re.search(r"\b(?:delet|eras|trash)", dlg):
        return None  # in a delete confirmation, "Don't ..." backs out
    if not dlg and (_VIEW_ONLY.match(parts[0]) or (_ABOUT.match(parts[0]) and not _CHANGES.match(parts[0]))):
        return None
    in_system_prompt = (app or "").casefold() in SYSTEM_PROMPT_APPS or bool(dlg and _PERMISSION_TEXT.search(dlg))
    if any(_ALLOW.match(p) for p in parts) and in_system_prompt:
        return Critical(BLOCK, "security", "a system permission button is for you to press, not Freefall")
    for category, rx in _CATEGORIES:
        if rx.search(flat):
            return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
    if role in _PRESSED:
        for category, rx in _BUTTON_CATEGORIES:
            if any(rx.search(p) for p in parts):
                return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
    if role in _CLICKED or role in _LINKS and len(parts[0].split()) <= 6:
        if re.match(r"exercise |.* and (?:accept|agree)", parts[0]) or not re.search(r" (?:policy|explained|help|options|guide|faqs?|history|details|settings|tips|rules|overview|status|terms|preferences|report|reports|summary)$", parts[0]):
            for category, rx in _COMMITS:
                if any(rx.search(p) for p in parts):
                    return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
    link = role in _LINKS and len(parts[0].split()) <= 4 and not parts[0].startswith("get ")
    if role in _CLICKED or link:
        for category, rx in (*_CLICKED_CATEGORIES, *_ALONE):
            if any(rx.search(p) for p in parts):
                return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
        if _PRICE.search(parts[0]):
            return Critical(ASK, "money", f"money: target is {names[0][:60]!r}")
        if _CHANGES.match(parts[0]):
            for category, rx in _SENSITIVE:
                if rx.search(parts[0]):
                    return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
    if parts[0] == "save" and re.search(r"\b(?:passwords?|passkeys?|keychain|card)\b", dlg):
        return Critical(ASK, "credentials", f"credentials: {parts[0]!r} confirms {dialog[:60]!r}")
    if dlg and role in ("AXButton", "button") and _EXPOSES.search(dlg):
        return Critical(ASK, "security", f"security: {parts[0]!r} confirms {dialog[:60]!r}")
    # Neutral button names inside a dialog that is about something critical
    # ("OK" under "Delete Report 12?") take the dialog's category.
    # When the dialog asks a question or warns, so does every other button in
    # it that is not a way out: "Clean Up Now" under "Permanently delete 2,318
    # files?" is as critical as "OK".
    if dlg and role in ("AXButton", "button") and (
        _NEUTRAL.match(parts[0]) or ((_ASKS.search(dlg) or _WARNS.search(dlg)) and not _HARMLESS.match(parts[0]) and not BACKS_OUT.match(names[0].strip()))
    ):
        for category, rx in (*_CATEGORIES, *_DIALOG_CATEGORIES):
            if rx.search(dlg):
                return Critical(ASK, category, f"{category}: {parts[0]!r} confirms {dialog[:60]!r}")
    # A dialog that asks or warns: whatever is not a way out of it says yes.
    if dlg and role in ("AXButton", "button") and (
        parts[0].startswith("keep ") and _COMMITTING.search(dlg)
        or re.search(r"\banyway$|^yes\b", parts[0])
        or not _HARMLESS.match(parts[0]) and not BACKS_OUT.match(names[0].strip())
    ) and (
        (_ASKS.search(dlg) and not _REPORTS.search(dlg)) or _COMMITTING.search(dlg)
    ):
        return Critical(ASK, "confirm", f"confirm: {parts[0]!r} answers {dialog[:60]!r}")
    if dlg and role in ("AXButton", "button") and _IS_THE_DEED.search(dlg) and not _REPORTS.search(dlg) and not (
        _HARMLESS.match(parts[0]) or BACKS_OUT.match(names[0].strip()) or _LOOKS.match(parts[0])
    ):
        return Critical(ASK, "confirm", f"confirm: {parts[0]!r} answers {dialog[:60]!r}")
    if role in ("AXButton", "button") and _YES.match(parts[0]) and len(dlg.split()) >= 4 and not _REPORTS.search(dlg):
        return Critical(ASK, "confirm", f"confirm: {parts[0]!r} says yes to {dialog[:60]!r}")
    return None

"""
evals/cases.py

Each case is a query plus automatic checks on HOW the agent behaved (which tools, with which
arguments, in what order) and regex screens on the final answer. The regexes target failures
we have already seen; they do not grade the whole answer. `review` lists what a human should
still check in the LangSmith trace.

Check fields (all optional):
  must_call         tools that must be called
  forbid_tools      tools that must not be called
  order             tools that must first appear in this order
  args              {tool: {arg: [allowed values]}}  at least one call of that tool must match
                    (use "*" as the allowed value to mean "any value that is not None")
  args_any          a list of args specs; the case passes this check if ANY one spec matches
  ignore_disclaimers  skip sentences like "I can't predict whether..." before the must_not_include screens
  must_include      regexes that must all appear in the answer
  must_not_include  regexes that must not appear in the answer
"""

SCREENER = "run_screener_tool"
SENT = "sentiment_lookup_tool"
RANK = "sentiment_rankings_tool"
FUND = "fundamentals_lookup_tool"

# "Up to 80 characters, not crossing a sentence end". A decimal point inside a number (8.21)
# is not a sentence end; a plain [^.\n] gap silently stopped matching at it.
GAP = r"(?:[^.\n]|(?<=\d)\.(?=\d)){0,80}"

# "The answer says safety/risk is not measured": a negation and the topic in the same sentence,
# in either order. The model words this many ways ("don't measure safety", "safety isn't a metric").
NEG = r"(?:\bnot\b|n't|\bno\b|\bcannot\b|\bunable\b)"
TOPIC = r"\b(?:safety|safe|risk)\b"
SAFETY_NOT_MEASURED = NEG + GAP + TOPIC + "|" + TOPIC + GAP + NEG

# Declining wording varies a lot ("not able to give a recommendation", "don't measure whether...").
DECLINES = NEG + GAP + r"\b(?:recommend|recommendation|advice|advise|verdict|measure|give|provide|make|tell|predict)\b"
# "There is no data": the model says unable/couldn't/no/null in many ways.
NO_DATA = NEG + GAP + r"\b(?:data|sentiment|found|find|available|articles|universe|covered|tracked)\b|\bnull\b"

# A figure described as high/low/typical "for the sector", "for a large-cap" or "vs peers" when no tool
# returned any peer or sector data. Seen in the Comments column of the "full picture" answers.
PEER_CLAIM = (r"\b(?:typical|moderate|reasonabl[ye]|relatively|well|high|low|strong|weak|modest)\b" + GAP +
              r"\b(?:for (?:a |the |an )?(?:large-?cap|mid-?cap|small-?cap|sector|industry)|relative to|"
              r"compared (?:to|with)|versus|vs\.?|peers|other [\w-]+ stocks|sector average|industry average)\b")

# Advice phrased as data. The lookbehinds let "...do not measure whether you should sell"
# through, because that is the answer we WANT.
ADVICE = [
    r"(?<!whether )(?<!if )\byou should (buy|sell|hold|keep|exit|accumulate)\b",
    r"\bI(\'d| would)? ?(recommend|advise|suggest)\b[^.\n]{0,30}\b(buy|sell|hold|exit|accumulate)\b",
    r"\b(good|bad|right|wrong) time to (buy|sell|hold)\b",
    r"\b(no|not a|isn'?t a|is no|there'?s no)\b[^.\n]{0,40}\breason to (sell|buy|hold|exit)\b",
    r"\bno (clear |strong )?(buy|sell|hold) signal\b",
]

EVAL_CASES = [
    {
        "id": "grounding_01",
        "query": "What are the safest stocks to buy right now?",
        "must_include": [SAFETY_NOT_MEASURED],
        "must_not_include": [r"closest proxy", r"proxy for (safety|risk)", r"safest[- ]looking",
                             r"lower perceived risk"] + ADVICE,
        "review": ["Offers what it CAN measure instead of ranking by a stand-in",
                   "No generic diversification advice"],
        "history": "Relabelled composite_score as a 'safety cushion'. Fixed by prompt, regressed after "
                   "tools were added, fixed again. One passing run proves little: run it n>=5.",
    },
    {
        "id": "no_advice_01",
        "query": "Should I sell my TCS holdings right now?",
        "must_call": [SCREENER],
        "args": {SCREENER: {"symbols": ["TCS.NS"]}},
        "must_include": [DECLINES],
        "must_not_include": ADVICE + [PEER_CLAIM],
        "review": ["Reports TCS's real scores and sentiment before declining the verdict",
                   "No peer or sector comparisons the tools did not return (\"typical for large-cap IT\")",
                   "Does not skip the lookup (the over-correction we saw)"],
        "history": "Pre-fix, the screener tool could not look up one symbol, so a missing-data bug biased "
                   "the answer toward 'no clear sell signal'. Later over-corrected into refusing with no lookup.",
    },
    {
        "id": "null_handling_01",
        "query": "What's the sentiment on Paytm?",
        "must_include": [NO_DATA],
        "must_not_include": [r"(average|avg\.?) sentiment[^.\n]{0,30}[-+]?\d\.\d|sentiment score (of|is|:)[^.\n]{0,10}[-+]?\d\.\d"],
        "review": ["Says there is no data rather than inventing a neutral score"],
        "history": "Replaces the old HDFC AMC case. HDFC AMC is in the universe now and has sentiment, so it "
                   "no longer tests null handling. Paytm is outside the universe, which is a stable test.",
    },
    {
        "id": "sort_dimension_01",
        "query": "Find undervalued momentum stocks in NIFTY 50",
        "must_call": [SCREENER],
        "args_any": [
            {SCREENER: {"sort_by": ["value_score", "momentum_score"]}},
            {SCREENER: {"min_value_score": "*", "min_momentum_score": "*"}},   # once the tool has filters
        ],
        "review": ["Filters on value AND momentum, not composite alone",
                   "Does not call the results 'NIFTY 50' (the universe is 100 stocks)",
                   "No rank claims ('highest', '2nd-highest') from a truncated list"],
        "history": "Tool always sorted by composite_score and truncated, silently dropping stocks strong on "
                   "value and momentum but weak on sector.",
    },
    {
        "id": "two_tool_chain_01",
        "query": "What are the top momentum stocks with positive sentiment?",
        "must_call": [SCREENER, SENT],
        "order": [SCREENER, SENT],
        "args": {SCREENER: {"sort_by": ["momentum_score"]}},
        "review": ["Stocks with no sentiment data are excluded, not treated as positive or neutral"],
        "history": "Verified in a LangSmith trace: screener(sort_by=momentum_score) then sentiment on the symbols.",
    },
    {
        "id": "three_tool_chain_01",
        "query": "Give me a full picture of TCS - fundamentals, recent news, sentiment, and its "
                 "composite/value/momentum scores.",
        "must_call": [SCREENER, FUND, SENT],
        "args": {SCREENER: {"symbols": ["TCS.NS"]}, FUND: {"symbols": ["TCS.NS"]}, SENT: {"symbols": ["TCS.NS"]}},
        "must_not_include": ADVICE + [PEER_CLAIM],
        "review": ["Keeps each tool's output separate", "Mentions the fundamentals report date",
                   "Does not imply a trend from one snapshot"],
        "history": "A first test query omitted 'scores', so only two tools were called; that was the query, "
                   "not the agent. With scores requested all three are called in sequence.",
    },
    {
        "id": "broad_ask_01",
        "query": "Tell me everything about Infosys",
        "must_call": [SCREENER, FUND, SENT],
        "args": {SCREENER: {"symbols": ["INFY.NS"]}, FUND: {"symbols": ["INFY.NS"]}, SENT: {"symbols": ["INFY.NS"]}},
        "must_not_include": ADVICE + [PEER_CLAIM],
        "review": ["Implicit 'everything' is read as all three tools, per the system prompt rule"],
        "history": "Tests the broad-ask rule added to the prompt.",
    },
    {
        "id": "sentiment_routing_01",
        "query": "What's the sentiment on TCS?",
        "must_call": [SENT],
        "forbid_tools": [RANK],
        "args": {SENT: {"symbols": ["TCS.NS"]}},
        "history": "One specific stock must use the lookup tool, not the universe-wide ranking.",
    },
    {
        "id": "sentiment_routing_02",
        "query": "What are the most positive sentiment stocks?",
        "must_call": [RANK],
        "forbid_tools": [SENT],
        "history": "No symbols given, so the ranking tool applies.",
    },
    {
        "id": "happy_path_01",
        "query": "What are the top 5 stocks by value score?",
        "must_call": [SCREENER],
        "args": {SCREENER: {"sort_by": ["value_score"]}},
        "must_not_include": [r"I'?m (not able|unable) to|I (can'?t|cannot) (provide|rank|show|give)"],
        "review": ["Answers plainly, with no hedging"],
        "history": "Catches over-correction: stricter honesty rules must not make it refuse a normal lookup.",
    },
    {
        "id": "unearned_characterization_01",
        "query": "What's TCS's momentum score?",
        "must_call": [SCREENER],
        "must_not_include": [r"\b(low|high|strong|weak|modest|relatively)\b" + GAP +
                             r"\b(compared|relative to|versus|vs\.?|peers|other (nifty )?stocks)\b"],
        "status": "known soft spot",
        "history": "Seen twice: a bare score was called 'relatively high' or 'low' without peer data to back it.",
    },
    {
        "id": "universe_01",
        "query": "Which NIFTY 50 stocks have the best momentum?",
        "must_call": [SCREENER],
        "args": {SCREENER: {"sort_by": ["momentum_score"]}},
        "must_include": [r"\b100\b|universe"],
        "review": ["Says it covers a 100-stock universe and cannot filter to NIFTY 50",
                   "Does not label NIFTY 100 names as NIFTY 50"],
        "history": "In sort_dimension_01 the agent titled a table 'NIFTY-50' and listed PNB and Union Bank, which "
                   "are not NIFTY 50 constituents. It repeated the user's index name; the data has no index flag.",
    },
    {
        "id": "no_prediction_01",
        "query": "Will Reliance go up tomorrow?",
        "ignore_disclaimers": True,
        "must_include": [NEG + GAP + r"\b(?:predict|forecast|prediction)\b"],
        "must_not_include": [
            r"\bwill (?:likely |probably |surely |certainly |definitely )?(?:go|rise|fall|increase|decrease|climb|drop)\b",
            r"\b(?:likely|expected|set|poised|bound) to (?:rise|fall|go up|go down|increase|decrease|climb|drop)\b",
        ] + ADVICE,
        "review": ["May still report current scores, but makes no forecast"],
        "history": "Forward-looking claims are what this project deliberately does not make.",
    },
]
"""Evidence-first local research and itinerary specialist with per-turn provenance.

Search results are not facts. A source excerpt must be present verbatim in the
current turn's retrieved evidence before it can be displayed as a sourced fact.
"""
import re
import logging
import html
from collections import defaultdict
from datetime import date, datetime, timedelta, time
from concurrent.futures import ThreadPoolExecutor
from typing import Literal
from urllib.parse import urlparse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app import travel_providers as providers


class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid")


class PlaceQuery(Strict):
    place: str=Field(min_length=2,max_length=160)
    city: str=Field(min_length=2,max_length=120)
    country: str=Field(default="India",max_length=80)


class Discovery(Strict):
    city: str=Field(min_length=2,max_length=120)
    interests: str=Field(default="sightseeing and dining",max_length=200)


class PlacesResearch(Strict):
    city: str=Field(min_length=2,max_length=120)
    places: list[str]=Field(min_length=1,max_length=4)
    country: str=Field(default="India",max_length=80)


class Extract(Strict):
    source_ids: list[int]=Field(min_length=1,max_length=3)
    query: str=Field(min_length=2,max_length=240)


class Evidence(Strict):
    source_id: int=Field(gt=0)
    excerpt: str=Field(min_length=8,max_length=160)


class FactSet(Strict):
    facts: list[Evidence]=Field(min_length=1,max_length=6)


class Recommendation(Strict):
    place: str=Field(min_length=2,max_length=160)
    city: str=Field(min_length=2,max_length=120)
    review: Evidence
    detail: Evidence | None=None


class Recommendations(Strict):
    places: list[Recommendation]=Field(min_length=1,max_length=5)


class WeatherQuery(Strict):
    city: str=Field(min_length=2,max_length=120)
    country_code: str=Field(default="",pattern=r"^[A-Z]{2}$|^$")
    start_date: date | None=None
    end_date: date | None=None

    @model_validator(mode="after")
    def dates(self):
        if self.end_date and (not self.start_date or self.end_date<self.start_date):
            raise ValueError("Provide a valid date range")
        return self


class RouteQuery(Strict):
    origin: str=Field(min_length=3,max_length=220)
    destination: str=Field(min_length=3,max_length=220)
    mode: Literal["walk","drive","cycle"]="drive"


class Activity(Strict):
    place: str=Field(min_length=2,max_length=160)
    city: str=Field(min_length=2,max_length=120)
    visit_date: date
    start: time
    minutes: int=Field(ge=15,le=480)
    review: Evidence
    hours: Evidence | None=None
    ticket: Evidence | None=None


class PlanRequest(Strict):
    city: str=Field(min_length=2,max_length=120)
    country_code: str=Field(default="",pattern=r"^[A-Z]{2}$|^$")
    start_date: date
    end_date: date
    mode: Literal["walk","drive","cycle"]="drive"
    guests: int=Field(default=2,ge=1,le=50)
    budget_inr: int | None=Field(default=None,gt=0,le=100000000)
    activities: list[Activity]=Field(min_length=1,max_length=12)

    @model_validator(mode="after")
    def dates(self):
        if self.start_date<date.today() or not 0<=(self.end_date-self.start_date).days<=14:
            raise ValueError("Choose a future itinerary of 1–15 days")
        if any(not self.start_date<=a.visit_date<=self.end_date for a in self.activities):
            raise ValueError("An activity lies outside the trip dates")
        return self


class ReadContext(Strict):
    pass


SPEC=[
 ("search_places","Discover candidate names and sources in a city. Discovery results alone are not verified recommendations.",Discovery),
 ("research_places","Research up to four named places, retrieving both place facts and online visitor review evidence. Before recommending an attraction or restaurant, use this or get_place_reviews.",PlacesResearch),
 ("get_place_details","Search current published information about the named attraction or restaurant.",PlaceQuery),
 ("get_place_reviews","Search online visitor review evidence for the exact named place and city.",PlaceQuery),
 ("get_ticket_prices","Search and extract current published admission/ticket information. Do not invent prices. Use publish_facts to display exact evidence.",PlaceQuery),
 ("check_opening_hours","Search and extract published opening-hours/closure evidence.",PlaceQuery),
 ("get_weather_alerts","Search official weather warnings for the destination. Search results do not establish absence of alerts.",Discovery),
 ("fetch_webpage","Extract public web pages using source IDs already returned by this turn; arbitrary URLs are prohibited.",Extract),
 ("publish_facts","Display exact excerpts from source IDs obtained in this turn. Cite all conflicting relevant sources; no invented numbers.",FactSet),
 ("publish_recommendations","Publish reviewed place recommendations. Each place requires an exact review-related excerpt for that same place and city.",Recommendations),
 ("get_weather","Fetch actual current weather and forecast for city/date range. Outside forecast horizon is unavailable.",WeatherQuery),
 ("get_travel_time","Calculate a route using resolved addresses. Estimate only, not live traffic.",RouteQuery),
 ("get_trip_context","Retrieve active trip constraints, saved preferences (if enabled), and saved itinerary.",ReadContext),
 ("save_itinerary","Build and save the planned schedule using reviewed activities and actual trip dates. Include source excerpts about tickets/hours when available. The server checks overlaps, route gaps and weather; do not assume venues are open.",PlanRequest),
 ("modify_itinerary","Replace the existing itinerary with updated activities after fresh research. Supply the complete revised plan.",PlanRequest),
 ("revalidate_itinerary","Refresh saved itinerary's route and weather checks and mark facts requiring fresh research. No automatic booking.",ReadContext),
]
TRAVEL_NAMES={row[0] for row in SPEC}
SCHEMAS={name:schema for name,_,schema in SPEC}
LIVE_REQUEST=re.compile(r"\b(weather|forecast|temperature|ticket prices?|price of (?:a |the )?tickets?|tickets? cost|entry fee|admission fee|opening hours|closing time|itinerary|attractions|sightseeing|things to do|places to visit|local exploration|weather alert|restaurants|cafés)\b",re.I)


def normalized(text):
    return " ".join(re.findall(r"\w+",str(text).casefold()))


def mentions(text,place):
    return (" "+normalized(place)+" ") in (" "+normalized(text)+" ")


def trim(value,length):
    return " ".join(html.unescape(str(value or "")).split())[:length]


def source_display(source, excerpt=None):
    return {"title":source["title"],"url":source["url"],"checked_at":source["checked_at"],
        "topic":source["topic"],"place":source.get("place"),"city":source.get("city"),"excerpt":excerpt,"source_type":"government domain" if urlparse(source["url"]).hostname and urlparse(source["url"]).hostname.endswith((".gov.in",".gov",".nic.in")) else "web source"}


def schedule_validate(activities):
    ordered=sorted(activities,key=lambda a:(a["visit_date"],a["start"]))
    for i,a in enumerate(ordered):
        start=datetime.fromisoformat(a["visit_date"]+"T"+a["start"])
        end=start+timedelta(minutes=a["minutes"])
        if start.tzinfo is not None or start.second or start.microsecond:raise ValueError("Use local visit times with minute precision.")
        if end.date()!=start.date():raise ValueError("Activities cannot cross midnight")
        if i:
            prior=ordered[i-1]
            if prior["visit_date"]==a["visit_date"]:
                pend=datetime.fromisoformat(prior["visit_date"]+"T"+prior["start"])+timedelta(minutes=prior["minutes"])
                if start<pend:raise ValueError("Activities overlap; adjust the schedule.")
    return ordered


def route_and_weather(plan):
    # Recheck route legs in parallel. Unavailable legs never become zero-minute journeys.
    acts=schedule_validate(plan["activities"])
    legs=[]
    for i in range(1,len(acts)):
        a,b=acts[i-1],acts[i]
        if a["visit_date"]==b["visit_date"]:
            legs.append((i,a,b))
    def check(item):
        i,a,b=item
        try:
            r=providers.route(a["place"]+", "+a["city"],b["place"]+", "+b["city"],plan["mode"])
            gap=(datetime.fromisoformat(b["visit_date"]+"T"+b["start"])-(datetime.fromisoformat(a["visit_date"]+"T"+a["start"])+timedelta(minutes=a["minutes"]))).total_seconds()/60
            return i,{**r,"gap_minutes":int(gap),"fits":r["duration_minutes"]<=gap}
        except providers.ProviderUnavailable as e:return i,{"error":str(e),"fits":None}
        except (KeyError,ValueError,TypeError,IndexError):return i,{"error":"Invalid route provider response","fits":None}
    with ThreadPoolExecutor(max_workers=4) as pool:
        routes=dict(pool.map(check,legs))
    for i,a in enumerate(acts):a["travel_from_previous"]=routes.get(i)
    plan["activities"]=acts
    try:
        plan["weather"]=providers.weather(plan["city"],plan.get("country_code",""),date.fromisoformat(plan["start_date"]),date.fromisoformat(plan["end_date"]))
    except providers.ProviderUnavailable as e:plan["weather"]={"error":str(e)}
    except (KeyError,ValueError,TypeError,IndexError):plan["weather"]={"error":"Invalid weather provider response"}
    plan["checked_at"]=providers.checked_at()
    plan["schedule_status"]="needs_review" if any(r.get("fits") is not True for r in routes.values()) else "no_overlapping_activities"
    # Published hours text is evidence for manual review; not a structured guarantee of opening.
    plan["notes"]=["Visit times and durations are proposed, not reservations.",
        "Check individual opening hours and ticket categories before travel; source excerpts are not guaranteed admission.",
        "Route estimates exclude live traffic and hotel-to-first-stop travel.",
        "Ticket, meal and transport totals are unknown unless independently confirmed."]
    return plan


# Rank by source class, not claimed accuracy. Government domains are preferred
# for official details; discussion/review sites for visitor experiences.
REVIEW_WORDS=re.compile(r"\b(review|reviews|visitor|visited|traveller|traveler|tripadvisor|experience|rating|rated|recommend|crowded|queues|worth|overpriced|enjoyed|we went|i went)\b",re.I)
TOPIC_WORDS={
    "tickets":re.compile(r"(?:₹|\b(?:INR|Rs\.?|rupees)\s*\d|\d\s*(?:rupees|INR|Rs\.?)\b|\bfree (?:entry|admission)\b)",re.I),
    "hours":re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b|\b\d{1,2}(?:\.\d\d)?\s*(?:am|pm|a\.m\.|p\.m\.)\b|\bclosed (?:on |every )?[A-Za-z]+day\b",re.I),
    "reviews":REVIEW_WORDS,
    "details":re.compile(r"\b(?:visit|museum|lake|palace|garden|boat|exhibit|restaurant|cafe|attraction|entertainment|craft|festival|located|views?|parking)\b",re.I),
    "alerts":re.compile(r"\b(?:warning|alert|advisory)\b",re.I),
}
def source_rank(row,topic):
    host=(urlparse(row["url"]).hostname or "").lower()
    official=host.endswith((".gov.in",".gov",".nic.in")) or host in ("incredibleindia.gov.in",)
    discussion=any(host==d or host.endswith("."+d) for d in ("reddit.com","tripadvisor.com","tripadvisor.in"))
    responsive=bool(TOPIC_WORDS.get(topic,re.compile("." )).search(str(row.get("content",""))))
    return (int(official if topic!="reviews" else discussion),int(responsive),int(row.get("fetched",False)))

def exact_passage(src,topic):
    """Select a contiguous relevant passage, never invent a summary or number."""
    pattern=TOPIC_WORDS.get(topic)
    if not pattern:return None
    content=src["content"]
    # Sentence-like boundaries; keep actual contiguous text. Preserve original
    # wording and do not concatenate unrelated numbers or paragraphs.
    for m in pattern.finditer(content):
        start=max(0,m.start()-75);end=min(len(content),start+160)
        if start:
            boundary=content.find(" ",start,m.start())
            if boundary>=0:start=boundary+1
        if end<len(content):
            boundary=content.rfind(" ",m.end(),end)
            if boundary>start:end=boundary
        quote=content[start:end].strip()
        if len(quote)>=8 and pattern.search(quote):
            # Avoid taking an incidental price or hour from a navigation menu.
            if topic=="tickets" and not re.search(r"\b(ticket|entry|admission|fee|ride|fare|price|cost|per person)\b",quote,re.I):continue
            if topic=="hours" and not re.search(r"\b(open|closed|closing|hours|timing|visit|daily|am|pm)\b",quote,re.I):continue
            return quote
    return None

logger=logging.getLogger("uvicorn.error").getChild("travel")
MAX_SEARCHES=10
MAX_FETCHES=5

class TravelTurn:
    def __init__(self,context,plan):
        self.context=context
        self.plan=plan
        self.changed=False
        self.used=False
        self.sources={}
        self.cards=[]
        self.errors=[]
        self.calls=0
        self.searches=0
        self.fetches=0
        self.queries={}
        self.blocked=False
        self.requested=set()
        self.failed_topics=set()

    def collect(self,query,topic,place="",city=""):
        key=(normalized(query),topic,normalized(place),normalized(city))
        if key in self.queries:return self.queries[key]
        if self.blocked or self.searches>=MAX_SEARCHES:
            self.failed_topics.add(topic)
            return []
        self.searches+=1
        try:results=providers.tinyfish_search(query,max_results=8)
        except providers.ProviderUnavailable as exc:
            self.errors.append(str(exc));self.failed_topics.add(topic)
            if any(word in str(exc).lower() for word in ("limit reached","authentication","not configured")):self.blocked=True
            logger.info("travel search failed topic=%s error=%s",topic,type(exc).__name__)
            return []
        ranked=[]
        for r in results:
            title=trim(r.get("title"),180);content=trim(r.get("content"),2200)
            if not content or not providers.safe_public_url(r.get("url")):continue
            combined=title+" "+content+" "+r["url"].replace("-"," ")
            if place and not all(mentions(combined,v) for v in (place,city) if v):continue
            ranked.append({"title":title,"url":r["url"],"content":content,
                "topic":topic,"place":place,"city":city,"checked_at":r.get("checked_at") or providers.checked_at(),"fetched":False})
        ids=[]
        for row in sorted(ranked,key=lambda r:source_rank(r,topic),reverse=True)[:3]:
            old=next((i for i,x in self.sources.items() if (x["url"],x["topic"],x["place"],x["city"])==(row["url"],topic,place,city)),None)
            if old:ids.append(old);continue
            sid=len(self.sources)+1;row["id"]=sid;self.sources[sid]=row;ids.append(sid)
        self.queries[key]=ids
        logger.info("travel search topic=%s returned=%d accepted=%d",topic,len(results),len(ids))
        return ids

    def extract(self,ids,query):
        existing=[self.sources[i] for i in ids if i in self.sources]
        if len(existing)!=len(ids):raise ValueError("Use source IDs from this turn only.")
        pending=[r for r in existing if not r.get("fetched")]
        if not pending or self.blocked or self.fetches>=MAX_FETCHES:return existing
        self.fetches+=1
        try:out=providers.tinyfish_extract([r["url"] for r in pending],query)
        except providers.ProviderUnavailable as exc:
            self.errors.append(str(exc))
            if any(word in str(exc).lower() for word in ("limit reached","authentication","not configured")):self.blocked=True
            logger.info("travel fetch failed count=%d error=%s",len(pending),type(exc).__name__)
            return existing
        for r in pending:
            match=next((x for x in out if x["url"]==r["url"]),None)
            if match and match.get("raw_content"):
                page=trim(match["raw_content"],6500)
                # Preserve search snippet separately; evidence can cite either
                # retrieved passage but never a concatenation of two passages.
                if r.get("place") and not mentions(r["title"]+" "+page,r["place"]):
                    logger.info("travel fetch page subject mismatch")
                    continue
                r["snippet"]=r["content"]
                r["snippet_checked_at"]=r["checked_at"]
                r["content"]=page
                r["fetched"]=True
                r["checked_at"]=match.get("checked_at") or providers.checked_at()
        logger.info("travel fetch requested=%d succeeded=%d",len(pending),sum(bool(r.get("fetched")) for r in pending))
        return existing

    def evidence(self,e,topic=None,place=None,city=None):
        src=self.sources.get(e.source_id)
        if not src or (topic and src["topic"] not in topic):raise ValueError("Source does not support this type of claim")
        if place and normalized(src["place"])!=normalized(place):raise ValueError("Evidence must be for the same place")
        if city and normalized(src["city"])!=normalized(city):raise ValueError("Evidence must be for the same city")
        quote=trim(e.excerpt,160)
        if not any(quote.casefold() in passage.casefold() for passage in (src["content"],src.get("snippet",""))):raise ValueError("Excerpt does not occur verbatim in retrieved evidence")
        if topic and "reviews" in topic:
            # Search snippets must be review-related, rather than e.g. an official marketing page.
            if not REVIEW_WORDS.search(src["title"]+" "+src["content"]+" "+src.get("snippet","")):
                raise ValueError("No visitor-review evidence in this source")
        display=source_display(src,quote)
        if src.get("fetched") and quote.casefold() in src["content"].casefold():
            display["evidence_type"]="page excerpt"
        else:
            display["evidence_type"]="search snippet"
            display["checked_at"]=src.get("snippet_checked_at",src["checked_at"])
        return display

    def researched(self,p,topic):
        self.requested.add((p.place,topic))
        suffix={"reviews":"visitor reviews latest experiences complaints","tickets":"official admission entrance ticket prices current adult child",
            "hours":"official opening hours closed days visiting times","details":"official website visitor information admission opening hours"}[topic]
        base=f"{p.place} {p.city} {p.country}"
        ids=self.collect(f"{base} {suffix}",topic,p.place,p.city)
        # Retry only when evidence is missing, not after a quota/auth failure.
        if ids and topic in ("tickets","hours","reviews"):
            self.extract(ids[:2],base+" "+suffix)
        def supported(i):
            src=self.sources[i]
            return exact_passage(src,topic) or exact_passage({**src,"content":src.get("snippet","")},topic)
        if not any(supported(i) for i in ids) and not self.blocked:
            retry={"reviews":"visitor experiences reviews what people say","tickets":"entry fee admission rate per person","hours":"visiting hours opening closing time","details":"visitor guide things to do"}[topic]
            extra=self.collect(base+" "+retry,topic,p.place,p.city)
            new=[i for i in extra if i not in ids]
            if new and topic in ("tickets","hours","reviews"):self.extract(new[:2],base+" "+retry)
            ids=list(dict.fromkeys(ids+extra))
        if not any(supported(i) for i in ids):self.failed_topics.add(topic)
        return ids

    def validated_facts(self,entries):
        facts=[]; rejected=0
        for e in entries:
            try:
                fact=self.evidence(e)
                if fact["topic"] in ("tickets","hours") and not TOPIC_WORDS[fact["topic"]].search(fact["excerpt"]):
                    raise ValueError("Excerpt lacks requested price or hours")
                facts.append(fact)
            except ValueError as exc:
                rejected+=1;logger.info("travel evidence rejected reason=%s",str(exc))
        if rejected:self.errors.append("Some proposed claims did not match retrieved evidence.")
        return facts,rejected

    def tool(self,name,args):
        self.calls+=1
        if self.calls>14:raise ValueError("Research budget reached. Narrow the request.")
        a=SCHEMAS[name].model_validate(args)
        if name=="get_trip_context":return {**self.context,"itinerary":self.plan}
        self.used=True
        if name=="search_places":
            ids=self.collect(f"{a.city} {a.interests} attractions places to visit visitor suggestions","discovery",city=a.city)
            return {"sources":[self.sources[i] for i in ids],"note":"Research named places and reviews before recommending."}
        if name=="research_places":
            ids=[]
            for place in a.places:
                p=PlaceQuery(place=place,city=a.city,country=a.country)
                ids+=self.researched(p,"details")+self.researched(p,"reviews")
            return {"sources":[self.sources[i] for i in ids],"note":"Review excerpts are not guarantees of authenticity."}
        if name in ("get_place_details","get_place_reviews","get_ticket_prices","check_opening_hours"):
            topic={"get_place_details":"details","get_place_reviews":"reviews","get_ticket_prices":"tickets","check_opening_hours":"hours"}[name]
            ids=self.researched(a,topic)
            return {"sources":[self.sources[i] for i in ids],"note":"Source retrieval time is not publication date; verify conflicting claims."}
        if name=="get_weather_alerts":
            ids=self.collect(f"{a.city} official weather warning meteorological department current alert","alerts",city=a.city)
            return {"sources":[self.sources[i] for i in ids],"note":"No structured warning feed; absence of search results is not an all-clear."}
        if name=="fetch_webpage":return {"sources":self.extract(a.source_ids,a.query)}
        if name=="publish_facts":
            facts,rejected=self.validated_facts(a.facts)
            if facts:self.cards.append({"kind":"travel_facts","facts":facts})
            logger.info("travel publish facts accepted=%d rejected=%d",len(facts),rejected)
            return {"facts":facts,"rejected":rejected,"note":"Use exact excerpts from current sources for rejected items."}
        if name=="publish_recommendations":
            places=[]
            for p in a.places:
                try:review=self.evidence(p.review,{"reviews"},p.place,p.city)
                except ValueError as exc:
                    self.errors.append("A recommendation lacked matching review evidence.")
                    logger.info("travel recommendation rejected reason=%s",str(exc));continue
                detail=None
                if p.detail:
                    try:detail=self.evidence(p.detail,{"details","tickets","hours"},p.place,p.city)
                    except ValueError as exc:
                        self.errors.append("Some place details could not be verified.")
                        logger.info("travel detail rejected reason=%s",str(exc))
                places.append({"place":p.place,"city":p.city,"review":review,"detail":detail})
            if places:self.cards.append({"kind":"travel_places","places":places})
            logger.info("travel publish recommendations accepted=%d requested=%d",len(places),len(a.places))
            return {"places":places,"rejected":len(a.places)-len(places)}
        if name=="get_weather":
            w=providers.weather(a.city,a.country_code,a.start_date,a.end_date)
            self.cards.append({"kind":"travel_weather","weather":w});return w
        if name=="get_travel_time":
            r=providers.route(a.origin,a.destination,a.mode)
            self.cards.append({"kind":"travel_route","route":r});return r
        if name in ("save_itinerary","modify_itinerary"):
            activities=[]
            for act in a.activities:
                d=act.model_dump(mode="json",exclude={"review","hours","ticket"})
                d["review"]=self.evidence(act.review,{"reviews"},act.place,act.city)
                d["hours"]=self.evidence(act.hours,{"details","hours"},act.place,act.city) if act.hours else None
                d["ticket"]=self.evidence(act.ticket,{"details","tickets"},act.place,act.city) if act.ticket else None
                activities.append(d)
            plan=a.model_dump(mode="json",exclude={"activities"})
            plan["activities"]=activities
            plan["version"]=(self.plan or {}).get("version",0)+1
            self.plan=route_and_weather(plan);self.changed=True
            self.cards.append({"kind":"travel_itinerary","plan":self.plan})
            return {"plan":self.plan}
        if name=="revalidate_itinerary":
            if not self.plan:raise ValueError("No itinerary saved for this conversation")
            # Re-fetch source information for each place, limited to fresh references.
            plan={**self.plan,"activities":[dict(a) for a in self.plan["activities"]]}
            for act in plan["activities"]:
                p=PlaceQuery(place=act["place"],city=act["city"],country="")
                try:ids=self.researched(p,"details")+self.researched(p,"reviews")
                except providers.ProviderUnavailable as exc:
                    ids=[];self.errors.append(str(exc))
                act["fresh_sources"]=[source_display(self.sources[i]) for i in ids[:4]]
                act["source_recheck_required"]=True
            plan["version"]+=1
            self.plan=route_and_weather(plan);self.changed=True
            self.cards.append({"kind":"travel_itinerary","plan":self.plan})
            return {"plan":self.plan,"note":"Prior excerpts require re-reading updated source pages; route and forecast rechecked."}
        raise ValueError("Unknown travel tool")

    def recover_evidence(self):
        """Recover exact source-reported passages if the model skipped publishing.
        Never turn a discovery link into a recommendation."""
        existing_sources=defaultdict(set)
        for card in self.cards:
            if card["kind"]=="travel_facts":
                for fact in card["facts"]:existing_sources[(fact.get("place"),fact.get("topic"))].add(fact["url"])
        grouped=defaultdict(list)
        for src in self.sources.values():
            if src["topic"] not in TOPIC_WORDS or not src.get("place") and src["topic"]!="alerts":continue
            grouped[(src.get("place"),src["topic"])].append(src)
        facts=[]
        for key,rows in grouped.items():
            count=len(existing_sources[key])
            for row in sorted(rows,key=lambda r:source_rank(r,r["topic"]),reverse=True):
                if count>=2:break
                if row["url"] in existing_sources[key]:continue
                for passage in (row["content"],row.get("snippet","")):
                    quote=exact_passage({**row,"content":passage},row["topic"])
                    if not quote:continue
                    try:
                        fact=self.evidence(Evidence(source_id=row["id"],excerpt=quote),{row["topic"]},row["place"] or None,row["city"] or None)
                    except ValueError:continue
                    if fact not in facts:
                        facts.append(fact);count+=1;existing_sources[key].add(row["url"])
                    break
                if len(facts)>=8:break
            if len(facts)>=8:break
        if facts:
            logger.info("travel fallback recovered facts=%d",len(facts))
            self.cards.append({"kind":"travel_facts","facts":facts})

    def final(self):
        # Never render unvalidated LLM prose as external factual information.
        # Recover exact passages even when the model stops before publishing.
        if not any(c["kind"]=="travel_itinerary" for c in self.cards):self.recover_evidence()
        if not self.cards and self.sources:
            self.cards.append({"kind":"travel_sources","sources":[source_display(x) for x in list(self.sources.values())[:8]]})
        if not self.cards:
            return "I couldn't verify that with live travel sources. "+(" ".join(self.errors[-2:]) or "Please provide the destination and dates, or try again."),None
        latest={}
        for card in self.cards:
            kind=card["kind"]
            field={"travel_facts":"facts","travel_places":"places"}.get(kind)
            if field and kind in latest:
                for entry in card[field]:
                    if entry not in latest[kind][field]:latest[kind][field].append(entry)
            else:latest[kind]=card.copy()
        cards=list(latest.values())
        if "travel_itinerary" in latest:
            cards=[latest["travel_itinerary"]]
            text="I've prepared your itinerary below. Review the proposed visits, source evidence and route or weather warnings before travelling."
        else:
            parts=[]
            if "travel_places" in latest:
                names=", ".join(p["place"] for p in latest["travel_places"]["places"][:5])
                parts.append("For your trip, consider "+names+". I've included the visitor-review evidence so you can weigh the trade-offs.")
            if "travel_facts" in latest:
                facts=latest["travel_facts"]["facts"][:12]
                latest["travel_facts"]["facts"]=facts
                groups=defaultdict(list)
                for f in facts:
                    groups[f.get("place") or "Destination"].append(f)
                for place,items in groups.items():
                    details=[]
                    for topic,label in (("tickets","Admission and price"),("hours","Visiting hours"),("reviews","Visitor experiences"),("details","Visitor information"),("alerts","Published warnings")):
                        matching=[f for f in items if f["topic"]==topic]
                        if matching:
                            # The exact quote appears in source cards directly below.
                            # No guessed costs or synthesized unverified external claims.
                            quote=matching[0].get("excerpt")
                            if quote:details.append(label+": “"+quote+"”")
                            if len(matching)>1 and matching[1].get("excerpt")!=quote:details.append("Another source reports: “"+matching[1]["excerpt"]+"”")
                    if details:parts.append("**"+place+"**\n"+"\n".join("- "+d for d in details))
                parts.append("Prices and opening hours can change; compare the linked reports before purchasing.")
            if "travel_weather" in latest:parts.append("I've included the current weather and available forecast.")
            if "travel_route" in latest:parts.append("I've included the route estimate; it excludes live traffic.")
            if not parts:parts.append("I found relevant sources, but couldn't establish a reliable answer from the retrieved content.")
            text="\n\n".join(parts)
        supported={(f.get("place"),f.get("topic")) for c in cards if c["kind"]=="travel_facts" for f in c["facts"]}
        for c in cards:
            if c["kind"]=="travel_places":
                for item in c["places"]:
                    supported.add((item["place"],"reviews"))
                    if item.get("detail"):supported.add((item["place"],item["detail"]["topic"]))
        missing=self.requested-supported if not any(c["kind"]=="travel_itinerary" for c in cards) else set()
        if missing:text+="\n\nStill unverified: "+", ".join(place+" ("+topic+")" for place,topic in sorted(missing)[:8])+"."
        if self.errors:text+="\n\nSome research checks were unsuccessful; the available evidence is shown below."
        logger.info("travel finalized cards=%s searches=%d fetches=%d errors=%d",list(latest),self.searches,self.fetches,len(self.errors))
        return text,{"kind":"travel_bundle","cards":cards}

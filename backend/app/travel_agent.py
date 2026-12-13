"""Evidence-first local research and itinerary specialist with per-turn provenance.

Search results are not facts. A source excerpt must be present verbatim in the
current turn's retrieved evidence before it can be displayed as a sourced fact.
"""
import re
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
    return normalized(place) in normalized(text)


def trim(value,length):
    return " ".join(str(value or "").split())[:length]


def source_display(source, excerpt=None):
    return {"title":source["title"],"url":source["url"],"checked_at":source["checked_at"],
        "topic":source["topic"],"excerpt":excerpt,"source_type":"government domain" if urlparse(source["url"]).hostname and urlparse(source["url"]).hostname.endswith((".gov.in",".gov",".nic.in")) else "web source"}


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

    def collect(self,query,topic,place="",city=""):
        results=providers.tinyfish_search(query,max_results=3)
        ids=[]
        for r in results:
            title=trim(r.get("title"),180);content=trim(r.get("content"),2200)
            if not content:continue
            if place and not all(mentions(title+" "+content+" "+r["url"].replace("-"," "),v) for v in (place,city) if v):
                continue
            sid=len(self.sources)+1
            self.sources[sid]={"id":sid,"title":title,"url":r["url"],"content":content,
                "topic":topic,"place":place,"city":city,"checked_at":providers.checked_at()}
            ids.append(sid)
        return ids

    def extract(self,ids,query):
        existing=[self.sources[i] for i in ids if i in self.sources]
        if len(existing)!=len(ids):raise ValueError("Use source IDs from this turn only.")
        out=providers.tinyfish_extract([r["url"] for r in existing],query)
        for r in existing:
            match=next((x for x in out if x["url"]==r["url"]),None)
            if match and match.get("raw_content"):
                r["content"]=trim(match["raw_content"],6500)
                r["checked_at"]=providers.checked_at()
        return existing

    def evidence(self,e,topic=None,place=None,city=None):
        src=self.sources.get(e.source_id)
        if not src or (topic and src["topic"] not in topic):raise ValueError("Source does not support this type of claim")
        if place and normalized(src["place"])!=normalized(place):raise ValueError("Evidence must be for the same place")
        if city and normalized(src["city"])!=normalized(city):raise ValueError("Evidence must be for the same city")
        quote=trim(e.excerpt,160)
        if quote.casefold() not in src["content"].casefold():raise ValueError("Excerpt does not occur verbatim in retrieved evidence")
        if topic and "reviews" in topic:
            # Search snippets must be review-related, rather than e.g. an official marketing page.
            if not re.search(r"\b(review|reviews|visitor|visited|traveller|traveler|tripadvisor|experience|rating|rated)\b",src["title"]+" "+src["content"],re.I):
                raise ValueError("No visitor-review evidence in this source")
        return source_display(src,quote)

    def researched(self,p,topic):
        suffix={"reviews":"visitor reviews latest experiences complaints","tickets":"official admission entrance ticket prices current adult child",
            "hours":"official opening hours closed days visiting times","details":"official website visitor information admission opening hours"}[topic]
        return self.collect(f"{p.place} {p.city} {p.country} {suffix}",topic,p.place,p.city)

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
            if topic in ("tickets","hours") and ids:
                try:self.extract(ids[:2],a.place+" "+topic)
                except providers.ProviderUnavailable:pass
            return {"sources":[self.sources[i] for i in ids],"note":"Source retrieval time is not publication date; verify conflicting claims."}
        if name=="get_weather_alerts":
            ids=self.collect(f"{a.city} official weather warning meteorological department current alert","alerts",city=a.city)
            return {"sources":[self.sources[i] for i in ids],"note":"No structured warning feed; absence of search results is not an all-clear."}
        if name=="fetch_webpage":return {"sources":self.extract(a.source_ids,a.query)}
        if name=="publish_facts":
            facts=[self.evidence(e) for e in a.facts]
            self.cards.append({"kind":"travel_facts","facts":facts})
            return {"facts":facts,"note":"Source-reported evidence, not independent guarantees."}
        if name=="publish_recommendations":
            places=[]
            for p in a.places:
                review=self.evidence(p.review,{"reviews"},p.place,p.city)
                detail=self.evidence(p.detail,{"details","tickets","hours"},p.place,p.city) if p.detail else None
                places.append({"place":p.place,"city":p.city,"review":review,"detail":detail})
            self.cards.append({"kind":"travel_places","places":places})
            return {"places":places}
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

    def final(self):
        # Model prose is never the authority for an external fact. Only server-checked
        # source excerpts, structured provider values and explicitly proposed plans render.
        if not self.cards and self.sources:
            self.cards.append({"kind":"travel_sources","sources":[source_display(x) for x in list(self.sources.values())[:8]]})
        if not self.cards:
            return "I couldn't verify that with live travel sources. "+(" ".join(self.errors[-2:]) or "Please provide the destination and dates, or try again."),None
        # Keep one latest itinerary and show the most relevant artifact types.
        latest={}
        for card in self.cards:latest[card["kind"]]=card
        cards=list(latest.values())
        if "travel_itinerary" in latest:
            cards=[latest["travel_itinerary"]]
            text="I've prepared your itinerary below. Review the proposed visits, source evidence and route or weather warnings before travelling."
        elif "travel_places" in latest:text="Here are places selected using your trip context and retrieved visitor-review evidence. Open the sources for further detail."
        elif "travel_facts" in latest:text="Here are the details reported by the retrieved sources. Check the quoted details and source links; prices and hours may change."
        elif "travel_sources" in latest:text="I found these sources, but couldn't establish the requested fact or a reviewed recommendation reliably. Please check the linked pages."
        else:text="Here is the latest information returned by the connected travel data providers."
        if self.errors:text+=" Some checks were unavailable; the plan is not fully verified."
        return text,{"kind":"travel_bundle","cards":cards}

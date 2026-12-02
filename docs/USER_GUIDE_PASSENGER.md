# Passenger Guide

The passenger site needs **no login**. Open the web interface (locally `http://127.0.0.1:5173`
after `npm run dev`; see the [README](../README.md)) and use the menu at the top.

> **About the data.** Route numbers, stops, stop order and timetables are reference data derived from
> the community [bmtc-gtfs](https://github.com/Vonter/bmtc-gtfs) dataset (ODbL) and are labelled
> "Reference data". **Crowding levels and fares are synthetic** (generated for this academic project)
> and are labelled "Synthetic". This is not an official BMTC service — check official BMTC sources
> before travelling.

![Home page](screenshots/01-home.jpg)

## 1. Find a route

**Routes** lists the 20 routes that start or end at Banashankari TTMC (shown in the source data as
"Banashankari Bus Station"), with service type (Ordinary, Vajra, Vayu Vajra), destination, number
of stops, distance and round-trip time. Type in the filter box to narrow the list by route number
or place, and click a route to open it.

![Route list](screenshots/02-routes.jpg)

## 2. Route details

A route page has three tabs.

- **Stops** — the ordered stops in both directions: *From Banashankari TTMC* and *To Banashankari
  TTMC*, with the distance (km) and scheduled minutes from the first stop. The TTMC is marked.

  ![Ordered stops](screenshots/03-route-stops.jpg)

- **Timetable** — scheduled departures for Weekday, Saturday or Sunday (today's day type is
  selected), grouped by hour, with the first and last departure. For today it also shows the
  **next departures** from the browser's clock. These are published timetable times, not
  real-time arrivals.

  ![Timetable](screenshots/04-route-timetable.jpg)

- **Typical crowding** — for each time band (Early, AM peak, Midday, PM peak, Late) and direction:
  the share of trips with standing passengers, the average peak load against the 40 seats, and a
  plain label: *usually seats available*, *sometimes crowded* (≥ 10 % of trips with standees) or
  *often crowded* (≥ 30 %). Computed from the last 28 days of **synthetic** trips.

  ![Typical crowding](screenshots/05-route-crowding.jpg)

The **Fare quote on this route** button opens the fare page with the route already selected.

## 3. Plan a journey (stop to stop)

**Plan a journey** finds every route that serves your two stops **in that order**.

1. Start typing the boarding stop in *From stop* (at least two letters) and pick a suggestion; the
   number next to each suggestion is how many routes serve it.
2. Do the same for *To stop* (the ⇅ button swaps the two).
3. Press **Search**.

Each result shows the route, direction, number of stops travelled, distance, scheduled travel time
and the **synthetic fare**. *Fare details* opens the fare quote for that journey. If nothing is
found, check the exact stop names or try the reverse direction.

![Journey search](screenshots/06-journey-search.jpg)

## 4. Fare quote

**Fare quote** calculates the fare between two stops on one route and direction. Choose the route,
the direction, *Board at* and *Get off at* (stops are listed in route order) and press **Get fare**.

The fare depends only on the **number of stops travelled** (stop-count fare model):

| Stops travelled | 1–3 | 4–7 | 8–12 | 13–18 | 19–25 | 26+ |
|---|---|---|---|---|---|---|
| Fare (₹, synthetic) | 10 | 15 | 20 | 25 | 30 | 35 |

If the destination is not after the boarding stop in the chosen direction, the database rejects the
quote and the page shows its message ("Destination must come after the boarding stop in this
direction"); choose the other direction.

![Fare quote](screenshots/07-fare-quote.jpg)

## 5. Complaints and feedback

**Complaint / feedback** lets you report a problem or share feedback.

1. Choose *Complaint* or *Feedback* and a **category** (overcrowding, delay, skipped stop, staff
   behaviour, bus condition, cleanliness, safety, fare/ticketing, other).
2. Write a **description** (10–2,000 characters).
3. Optionally add the route, the bus registration (e.g. `SYN-BUS-0001`), the date of the incident,
   a rating (1–5 stars) and your contact details. Contact details are visible **only to
   administrators**.
4. Press **Submit**. Route and bus are checked against the database; an unknown value is reported
   so you can correct it.

You receive a **tracking code** such as `CMP-20261202-AB12CD`. Keep it.

![Complaint form](screenshots/08-complaint-form.jpg)

## 6. Track a complaint

**Track complaint**: enter the tracking code (upper or lower case) and press **Track**. You see the
current status — *Open*, *In progress*, *Resolved* or *Rejected* — and the history of status changes
with dates. The description and your contact details are not shown on this public page.

![Complaint tracking](screenshots/09-complaint-tracking.jpg)

## Messages you may see

| Message | Meaning |
|---|---|
| *Rejected by a database rule* | the database refused the request (e.g. a reversed journey); the text says why |
| *Please check the input* | a field is missing or invalid; the fields are listed |
| *Not found* | unknown route or tracking code |
| *Connection problem* | the API is not reachable (is it running?) |

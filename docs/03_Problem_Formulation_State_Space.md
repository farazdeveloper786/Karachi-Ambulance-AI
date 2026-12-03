# Karachi Emergency AI - Problem Formulation and State Space

## 1. Scope

Karachi Emergency AI handles two connected problems:

1. **The emergency-response problem (multi-agent):** from a reported emergency, decide the destination hospital and the ambulance, then move that ambulance through its mission states until the patient is delivered.
2. **The route-finding problem (search):** for each leg of the mission, find the least-cost path on the Karachi road graph from a start point to a goal point.

This document formulates both problems formally and defines the task environment.

## 2. PEAS Task Environment

| PEAS element | Karachi Emergency AI specification |
|---|---|
| **Performance measure** | Minimise ambulance response time (base -> patient) and total time (patient -> hospital); deliver the patient to a hospital with the right specialty; serve every emergency (queue when the fleet is busy); keep ALS units for critical cases; never assign one ambulance to two missions. |
| **Environment** | The Karachi drivable road network (185,005 intersections, 512,031 directed segments), 56 hospitals with specialties, the ambulance fleet at those hospitals, time-of-day traffic, road closures and incoming emergencies. |
| **Actuators** | Dispatch an ambulance, choose the destination hospital, choose and change the route, update ambulance and mission status, queue an emergency, show alerts, directions and first aid. |
| **Sensors** | Map click or place search (location), emergency form and free text (type, symptoms, danger signs), database (hospital specialties, free ambulances per base), Karachi clock (traffic level), simulated ambulance position, road-closure reports. |

### Environment Property Classification

| Property | Classification | Basis |
|---|---|---|
| Observability | **Partially observable** | Real traffic is unknown and is estimated from the time of day; symptoms are reported by a caller, not measured. |
| Number of agents | **Multi-agent (cooperative)** | Five agents (Triage, Hospital, Dispatch, Routing, Fleet) share one goal: get the patient to the right care quickly. |
| Predictability | **Stochastic** | Traffic, road closures and new emergencies change the outcome of the same action. Each search itself is deterministic over a fixed weight snapshot. |
| Temporal structure | **Sequential** | A dispatch now decides which ambulances are free for the next call. |
| Change during deliberation | **Dynamic** | Roads can be closed while an ambulance is driving, which triggers re-planning. |
| State/action representation | **Continuous, discretised into a graph** | Positions are continuous coordinates; roads become nodes and directed edges, and a clicked point is snapped onto a road segment. |

## 3. Formal Problem Formulation

### 3.1 Route-Finding Problem

Each mission leg is the search problem

$$
\mathcal{P}_{route} = (S, s_0, A, T, G, c).
$$

**State set.** \(S = V\), the set of road intersections and dead ends of the Karachi graph \(G=(V,E)\), \(|V| = 185{,}005\).

**Initial state.** The start point \(p\) (an ambulance base, or the patient) is projected onto its nearest road segment \(\sigma\) at fraction \(f\in[0,1]\) along it. This gives a *virtual start* with up to two first nodes:

$$
s_0 = \{\, v_{end}(\sigma^{\rightarrow}) : w(\sigma^{\rightarrow})(1-f),\;\; v_{end}(\sigma^{\leftarrow}) : w(\sigma^{\leftarrow})\,f \,\}
$$

Only directions allowed on a one-way street are included.

**Actions.** \(A(u) = \{\, e=(u,v)\in E : e \notin B \,\}\), meaning drive along any outgoing road segment that is not closed (\(B\) is the set of blocked edges).

**Transition model.** \(T(u, e=(u,v)) = v\).

**Goal test.** The goal point \(q\) is snapped in the same way. The goal nodes are the start nodes of the destination segment in each allowed direction, each with a finishing cost:

$$
G = \{\, v_{start}(\tau^{\rightarrow}) : w(\tau^{\rightarrow})\,f_q,\;\; v_{start}(\tau^{\leftarrow}) : w(\tau^{\leftarrow})(1-f_q) \,\}.
$$

**Path cost.** The sum of edge weights plus the start and finish costs. With `optimize = time` and traffic level \(\ell\):

$$
c(e) = \frac{\text{length}(e)}{\text{speed}(e)/3.6 \times \phi_\ell(\text{class}(e))}\ \text{seconds},
$$

where \(\phi_\ell\) is the traffic factor of the road class (see section 3.4). With `optimize = distance`, \(c(e)=\text{length}(e)\) in metres. All costs are non-negative.

### 3.2 Emergency-Response Problem

For one emergency, the mission state is

$$
s = (\text{type}, \text{priority}, \text{unit}, \text{hospital}, \text{ambulance}, \text{status}, \text{leg}, \text{progress}).
$$

**Initial state.** An emergency has just been reported (type unknown or selected, no hospital, no ambulance).

**Goal state.** `status = completed`: the patient has been delivered to the chosen hospital and the ambulance is `available` again.

**Actions and their agents:**

| Action | Agent | Precondition |
|---|---|---|
| Classify (type, priority, unit, specialty) | Triage | Report received |
| ChooseHospital(h) | Hospital | Triage done; road times known |
| ChooseBase(b, unit) | Dispatch | At least one base has a free ambulance |
| Reserve(ambulance) | Fleet | Ambulance `available` (row lock) |
| Plan(leg) / Reroute(leg) | Routing | Snapped start and goal; a leg edge is blocked (for reroute) |
| Queue | Dispatch | No free ambulance |
| Transition(status) | Fleet | Allowed by the mission state machine |

### 3.3 Mission State Transitions

$$
T(s,a)=
\begin{cases}
\text{queued} & s=\text{reported},\ \text{no free ambulance},\\
\text{dispatched} & s\in\{\text{reported},\text{queued}\},\ a=\text{Reserve},\\
\text{on\_scene} & s=\text{dispatched},\ a=\text{ArriveScene},\\
\text{transporting} & s=\text{on\_scene},\ a=\text{Depart},\\
\text{completed} & s=\text{transporting},\ a=\text{ArriveHospital},\\
\text{cancelled} & s\in\{\text{dispatched},\text{on\_scene},\text{transporting}\},\ a=\text{Cancel},\\
\text{undefined} & \text{otherwise}.
\end{cases}
$$

The ambulance has a parallel state: `available -> dispatched -> on_scene -> transporting -> available` (plus `maintenance`, set by the administrator).

### 3.4 Traffic Factors

| Traffic group | Road classes | Light | Normal | Rush |
|---|---|---|---|---|
| highway | motorway, trunk (+ links) | 1.00 | 0.86 | 0.64 |
| arterial | primary, secondary (+ links) | 1.00 | 0.76 | 0.52 |
| collector | tertiary, unclassified | 1.00 | 0.82 | 0.64 |
| local | residential, living street | 1.00 | 0.90 | 0.80 |

Level by Karachi time (UTC+5): **light** 23:00-06:00, **rush** 08:00-11:00 and 17:00-21:00, **normal** otherwise.

## 4. State-Space Diagram

```mermaid
stateDiagram-v2
    [*] --> Reported: operator clicks map / types description
    Reported --> Triage: Triage Agent (rules + Naive Bayes)
    Triage --> HospitalChosen: Hospital Agent (multi-goal UCS + utility)
    HospitalChosen --> Queued: Dispatch Agent - no free ambulance
    HospitalChosen --> Dispatched: Dispatch Agent (reverse UCS) + Fleet Agent reserve
    Queued --> Dispatched: Fleet Agent frees a unit (serve queue)
    Dispatched --> Dispatched: road closed -> Routing Agent re-plans (A*)
    Dispatched --> OnScene: ambulance reaches patient (leg 1 done)
    OnScene --> Transporting: patient loaded
    Transporting --> Transporting: road closed -> re-plan leg 2
    Transporting --> Completed: delivered to hospital, ambulance freed
    Dispatched --> Cancelled
    OnScene --> Cancelled
    Transporting --> Cancelled
    Completed --> [*]
    Cancelled --> [*]
```

## 5. Algorithm Comparison on the Same Problem

Measured on the live system (`POST /api/lab/search`, normal traffic, optimise by time):

| Route | Straight line | Algorithm | Travel time | Distance | Nodes expanded | Optimal |
|---|---|---|---|---|---|---|
| Clifton -> Gulshan-e-Iqbal | 13.4 km | BFS | 36.5 min | 26.5 km | 45,721 | No |
| | | UCS | 27.5 min | 19.9 km | 54,730 | Yes |
| | | **A\*** | **27.5 min** | **19.9 km** | **35,755** | **Yes** |
| Lyari -> Malir | 20.0 km | BFS | 38.0 min | 28.5 km | 159,525 | No |
| | | UCS | 30.0 min | 23.3 km | 113,459 | Yes |
| | | **A\*** | **30.0 min** | **23.3 km** | **44,101** | **Yes** |

UCS and A\* always return the same optimal cost. Across the four test routes A\* expanded 35-61% fewer intersections than UCS in time mode and 77-90% fewer in distance mode, where the straight-line heuristic is tighter. BFS minimises the number of road segments, not time, so its routes were 15-35% slower. Full results are in `10_Testing_Report_and_QA.md`.

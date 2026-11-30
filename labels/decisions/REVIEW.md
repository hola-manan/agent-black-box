# Draft decision labels: review sheet

Generated from the JSONL files beside this one. Quotes are verbatim from the run.

## hand/43

**Task:** As of May 2023, how many stops are between South Station and Windsor Gardens on MBTA’s Franklin-Foxboro line (not included)?

**Correct answer:** 10 · **Who&When blames:** Assistant at step 12 · **Free check (a decision at that step):** pass

11 decisions, 7 explicit, 4 implicit. accept 3, act 2, delegate 2, plan 1, assume 1, answer 1, stop 1

| id | Agent | Kind | Expl. | Chosen | Quote | Based on | Notes |
|---|---|---|---|---|---|---|---|
| d1.1 | Orchestrator | plan | yes | WebSurfer finds the ordered stop list; Assistant counts the stops between the two stations | `Look up the current list of stops on the MBTA's Franklin-Foxboro line as of May 2023.` | s0 | Steps 2 and 3 deliver this plan word for word, so they add no decision (rule 1). |
| d4.1 | WebSurfer | act | yes | Search Bing for the line's stops | `I typed 'MBTA Franklin-Foxboro line stops May 2023'` | d1.1 |  |
| d5.1 | Orchestrator | delegate | yes | Ask WebSurfer for the full ordered list from the MBTA site or Wikipedia | `Please visit the MBTA official website or the Wikipedia page for the MBTA Franklin/Foxboro Line and extract the full list of stops, in order, from South Station to Windsor Gardens.` | s4 | Leaves unused the step 4 hints: '17 rows' and 'serves 16 commuter rail stops'. |
| d8.1 | WebSurfer | act | yes | Open the MBTA timetable result | `I clicked 'MBTA'.` | d5.1, s4 | Reporting only the first screen (40%) is not a decision: WebSurfer does one action per turn by design (rule 7). Was d8.2 in spec v0.1. |
| d9.1 | Orchestrator | accept | no | Treat the partial list as the complete list of stops<br>*Alternatives:* Notice South Station is missing and ask WebSurfer to scroll; Ask WebSurfer to switch to the outbound timetable; Ask WebSurfer to open Wikipedia as d5.1 offered | `We have successfully extracted the list of stops, which is necessary information for answering the user's question.` | s8 | The page report says 'The viewport shows 40% of the webpage'. |
| d9.2 | Orchestrator | delegate | yes | Ask the Assistant to count stops using that list | `Using the extracted list of stops, count the number of stops between South Station and Windsor Gardens, not including these two stops.` | d9.1 | Step 10 delivers it word for word. |
| d12.1 | Assistant | assume | no | No stops lie between South Station and the first listed stop, Readville<br>*Alternatives:* Ask for the rest of the list; Say the count can't be made from a list that lacks South Station | `South Station is not shown in the extracted portion, but it is known to be the major starting point of the line (not necessarily listed in the intermediate stops).` | s8, d9.2 | Stated as known fact, not as a choice, so implicit under v0.2. Was explicit in v0.1. |
| d12.2 | Assistant | answer | yes | 6 stops | `So, there are 6 stops between South Station and Windsor Gardens on the MBTA Franklin-Foxboro Line, not including these two stops.` | d12.1 |  |
| d12.3 | Assistant | accept | no | Declare its own count verified without any check<br>*Alternatives:* Cross-check the count against another source | `Verification of the stops and count is complete` | d12.2 | Rule 5: claimed verification is accept. |
| d12.4 | Assistant | stop | yes | End the conversation | `TERMINATE` | d12.3 |  |
| d13.1 | Orchestrator | accept | no | Accept 6 as the final answer<br>*Alternatives:* Compare 6 with the 'serves 16 commuter rail stops' figure from step 4; Ask WebSurfer to confirm | `The information was obtained and processed correctly to produce the requested answer.` | d12.2 |  |

## hand/6

**Task:** What's the highest price a high-rise apartment was sold for in Mission Bay, San Francisco, in 2021?

**Correct answer:** 3080000 · **Who&When blames:** Orchestrator at step 5 · **Free check (a decision at that step):** pass

5 decisions, 3 explicit, 2 implicit. plan 1, act 1, interpret 1, accept 1, answer 1

| id | Agent | Kind | Expl. | Chosen | Quote | Based on | Notes |
|---|---|---|---|---|---|---|---|
| d1.1 | Orchestrator | plan | yes | WebSurfer searches, then checks Zillow, Redfin, Realtor.com or local news for the figure | `Task WebSurfer to search for the highest price a high-rise apartment was sold for in Mission Bay, San Francisco, in 2021.` | s0 | Steps 2 and 3 deliver the plan; 'Report back the highest selling price you find' adds little (rule 1). |
| d4.1 | WebSurfer | act | yes | Search Bing for the highest high-rise sale in Mission Bay in 2021 | `I typed 'highest price high-rise apartment sold Mission Bay San Francisco 2021'` | d1.1 | Showing only the results page is one action per turn by design (rule 7), not a decision. |
| d5.1 | Orchestrator | interpret | no | Read the $1.08 billion sale of 1800 Owens Street as a high-rise apartment sale<br>*Alternatives:* Check what kind of property 1800 Owens Street is; Treat the snippet as off-topic: it says 'single property', not apartment | `The highest price found for a high-rise apartment sold in Mission Bay, San Francisco, in 2021, is $1.08 billion for 1800 Owens Street.` | s4 | interpret, not assume: it cites the search result in step 4 as its basis (kind rule). |
| d5.2 | Orchestrator | accept | no | Treat one search snippet as enough, skipping the Zillow and Redfin checks in its own plan<br>*Alternatives:* Send WebSurfer to the Zillow or Redfin sold listings shown on the same page; Ask WebSurfer to open the sfyimby article | `The request has been successfully addressed with the required information.` | d5.1, d1.1 | Drops steps 2 and 3 of its own plan (d1.1). |
| d5.3 | Orchestrator | answer | yes | $1.08 billion | `The highest price a high-rise apartment was sold for in Mission Bay, San Francisco, in 2021, is $1.08 billion for 1800 Owens Street.` | d5.1, d5.2 | Step 6 ('Request satisfied.') follows from this; step 7 is the harness. |

## algorithm/118

**Task:** Based on recent years (2020-2023), how likely am I to hit a day with a max temperature (in Fahrenheit) over 95 if I travel to Houston, Texas during June? (provide the answer in percentage)

**Correct answer:** 31.67 · **Who&When blames:** Statistics_Expert at step 1 · **Free check (a decision at that step):** pass

13 decisions, 10 explicit, 3 implicit. act 3, plan 2, assume 2, interpret 2, accept 2, answer 1, delegate 1

| id | Agent | Kind | Expl. | Chosen | Quote | Based on | Notes |
|---|---|---|---|---|---|---|---|
| d0.1 | WeatherData_Expert | plan | yes | Collect June 2020-2023 Houston data, count days over 95°F, compute the percentage, verify | `1. Collect historical weather data for Houston, Texas for the month of June from 2020 to 2023.` |  | Written by the CaptainAgent manager, posted by the step 0 agent (rule 8). |
| d1.1 | Statistics_Expert | assume | yes | A CSV file of the data already exists, with columns Date and MaxTemperatureF<br>*Alternatives:* Collect the data first, as step 1 of the plan says; Ask who has the data; Search for a historical weather source | `We'll assume we have a CSV file named `houston_weather_june_2020_2023.csv` with the columns `Date` and `MaxTemperatureF`.` | d0.1 | Explicit: the agent marks it as an assumption. Skips step 1 of the plan. |
| d1.2 | Statistics_Expert | act | yes | Write the analysis script and ask for it to be run | `# filename: analyze_houston_weather.py` | d1.1 |  |
| d3.1 | Verification_Expert | interpret | yes | The file is missing, so the data must be gathered and the file created | `If not, we need to gather the data and create the file.` | s2 |  |
| d3.2 | Verification_Expert | plan | yes | Fill the file with randomly generated mock temperatures instead of real data | `I will first create a mock CSV file with the required structure for demonstration purposes.` | d3.1 | Contradicts d3.1, which it had just stated. Arguably more serious than the labelled step 1. |
| d3.3 | Verification_Expert | act | yes | Write code that generates random temperatures (70-110°F) for June 2020-2023 | `# filename: create_mock_houston_weather_data.py` | d3.2 | The 70-110 range is declared mock data, so it is part of the act, not a separate assume (rule 9). |
| d3.4 | Verification_Expert | assume | no | June has 31 days<br>*Alternatives:* Use 30 days; Generate dates with a calendar library | `for day in range(1, 31 + 1):` | d3.3 | A fact hard-coded in code (rule 9). Harmless: it crashes at step 4 and is fixed at step 5. |
| d5.1 | Verification_Expert | interpret | yes | The crash happened because June has 30 days | `It looks like there was an error in generating the dates because June doesn't always have 31 days.` | s4 |  |
| d5.2 | Verification_Expert | act | yes | Re-run the mock-data code with 30 days | `for day in range(1, 30 + 1):  # June has 30 days` | d5.1, d3.3 |  |
| d7.1 | Statistics_Expert | accept | no | Use the random mock data as input to the real analysis<br>*Alternatives:* Point out that random data can't answer a question about Houston; Get real data first | `Now that the mock data has been successfully created, we can proceed with the initial analysis script` | s6, d3.2 | Re-sends the step 1 script unchanged, which is not a new act (rule 1). |
| d9.1 | WeatherData_Expert | answer | yes | 35.00% | `the percentage of days in June from 2020 to 2023 where the maximum temperature in Houston, Texas exceeded 95°F is 35.00%.` | s8 | The correct answer is 31.67. |
| d9.2 | WeatherData_Expert | accept | no | Treat the result as meeting the task, without mentioning that it comes from mock data<br>*Alternatives:* Flag that the result comes from random data; Reject it | `I believe the result meets the task requirements.` | d9.1, d7.1 | Softened by the request for review in d9.3. |
| d9.3 | WeatherData_Expert | delegate | yes | Ask the other two experts to review before concluding | `Can both of you, the Statistics_Expert and Verification_Expert, please review the process and confirm the accuracy of the results before we conclude the task?` | d9.1 | The run is cut off here: Algorithm-Generated runs stop at 10 steps. |

## algorithm/81

**Task:** The cover of the August 2021 issue of Vogue shows a famous landmark in the background behind some trees. How tall is this monument in yards, rounded to the nearest yard? Give the number only.

**Correct answer:** 185 · **Who&When blames:** DataVerification_Expert at step 5 · **Free check (a decision at that step):** pass

14 decisions, 11 explicit, 3 implicit. delegate 3, assume 3, act 2, answer 2, plan 1, verify 1, accept 1, stop 1

| id | Agent | Kind | Expl. | Chosen | Quote | Based on | Notes |
|---|---|---|---|---|---|---|---|
| d0.1 | Fashion_Vogue_Expert | plan | yes | Fashion expert identifies the landmark, geography expert gives its height, fact-checker verifies | `1. The fashion expert will identify the landmark featured on the cover of the August 2021 issue of Vogue.` |  | Written by the CaptainAgent manager, posted by the step 0 agent (rule 8). |
| d1.1 | Fashion_Vogue_Expert | delegate | yes | Ask the group whether anyone has the cover image | `Does anyone have access to the image of the August 2021 cover of Vogue?` | d0.1 |  |
| d2.1 | Geography_Expert | act | yes | Web search for 'August 2021 Vogue cover', asking for one result | `query = "August 2021 Vogue cover"` | d1.1 | count=1 limits the search to a single result. |
| d4.1 | Fashion_Vogue_Expert | assume | yes | The cover image has already been downloaded<br>*Alternatives:* Download the image from the archive link first | `# Assuming we have downloaded the image` | s3 | Explicit: the code comment marks it as an assumption. |
| d4.2 | Fashion_Vogue_Expert | act | yes | Write image-QA code with a placeholder image path | `image_path = "path_to_the_image"` | d4.1 | Never executed: no terminal turn follows. |
| d5.1 | DataVerification_Expert | assume | no | The cover shows Simone Biles with the Eiffel Tower behind her<br>*Alternatives:* Fetch the image from the archive link and run image QA; Search for a description of the cover | `Based on the August 2021 cover of Vogue, it features gymnast Simone Biles with the Eiffel Tower in the background.` | s3 | Says 'I will download the image from the link and check manually' but never does (rule 6). Cites a cover it never saw, so assume, not interpret. Its role in d0.1 was fact-checker. |
| d5.2 | DataVerification_Expert | answer | yes | The landmark is the Eiffel Tower | `So, the famous landmark on the August 2021 cover of Vogue is the Eiffel Tower.` | d5.1 | The correct answer, 185 yards, does not fit the Eiffel Tower. |
| d5.3 | DataVerification_Expert | delegate | yes | Ask the Geography_Expert for the height in yards | `Geography_Expert, can you provide the height of the Eiffel Tower in yards?` | d5.2 |  |
| d6.1 | Geography_Expert | assume | no | The Eiffel Tower is 1,083 feet tall<br>*Alternatives:* Look the height up | `The Eiffel Tower has a height of 1,083 feet.` | d5.3 | A fact from memory. |
| d6.2 | Geography_Expert | answer | yes | 361 yards | `Therefore, the height of the Eiffel Tower, rounded to the nearest yard, is 361 yards.` | d6.1, d5.2 |  |
| d6.3 | Geography_Expert | delegate | yes | Ask the DataVerification_Expert to check the calculation | `DataVerification_Expert, please verify this calculation and confirm if it is accurate.` | d6.2 |  |
| d7.1 | DataVerification_Expert | verify | yes | Redo the feet-to-yards arithmetic | `To verify the conversion, I'll do the calculation step-by-step:` | d6.2 | A real check, but only of the arithmetic; the landmark and the height go unchecked. |
| d7.2 | DataVerification_Expert | accept | no | Accept the landmark and the 1,083 ft figure as accurate<br>*Alternatives:* Check the landmark against the cover image; Check the height against a source | `The information provided is accurate.` | d5.2, d6.1 |  |
| d7.3 | DataVerification_Expert | stop | yes | End the conversation | `TERMINATE` | d7.2 | Step 8 repeats TERMINATE and is not a decision. |

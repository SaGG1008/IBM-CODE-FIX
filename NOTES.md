# What I Checked and What I Learned

## 1. What the Agent Got Wrong

While working on this repository with IBM Bob, I noticed a few mistakes in the original code and during the fixing process.

- The `wear_percent` calculation was using floor division (`//`) instead of normal division. Because of this, cars approaching their service limit were not being flagged correctly.
- The `needs_service` function did not handle missing service readings properly. It could incorrectly flag a vehicle even when its service history was unavailable.
- The fleet report had problems with missing readings and average wear calculations. It could crash when a vehicle had incomplete information.
- The miles conversion factor was incorrect. It was producing inaccurate distance values.

I also checked some of Bob's explanations instead of accepting them immediately. For example, it initially suggested that some repository files had encoding problems. I checked the files and found that the issue was related to console display rather than corrupted file contents.

Another mistake was an incorrect expected value in one of the tests. I verified the calculation and found that the expected result, not the implementation, was wrong.

These checks helped me understand why reviewing AI-generated code is important.

## 2. What I Checked Before Accepting the Changes

After the modifications, I reviewed the changes and checked the test results.

The following checks were performed:

- Ran the complete pytest suite. The latest reported result was 286 passing tests.
- Checked the wear calculation using vehicles close to the service limit.
- Verified that vehicles with missing service readings are handled without crashing the report.
- Checked that the 15,000 km service interval remained unchanged.
- Verified that the 80% warning threshold was preserved.
- Checked the kilometres-to-miles conversion.
- Reviewed the logging behaviour and configuration loading.
- Checked the code for unnecessary comparisons and outdated coding practices.
- Ran the analysis script to review the breakdown-risk results.

The configuration values in `settings.cfg` were kept unchanged. The updated code reads the relevant rules from the configuration file instead of maintaining separate copies.

## 3. What the Data Actually Showed

The breakdown analysis was performed using `fleet_history.csv`, which contains information about 120 vehicles, including 26 vehicles that experienced breakdowns.

The results showed that:

- Kilometres driven since the last service had the strongest relationship with breakdowns.
- Average daily kilometres also showed a useful relationship.
- Load factor showed a similar signal to average daily kilometres.
- Total odometer reading did not show a meaningful difference between the two groups.
- Vehicle age also did not provide a meaningful separation.

One thing that surprised me was that total mileage and vehicle age were not the strongest indicators of breakdown risk.

Instead, the distance travelled since the last service and daily vehicle usage provided more useful information.

The analysis reported an AUC of 85.9% on the training data and 83.0% using five-fold cross-validation.

Since the dataset contains only 26 breakdown cases, I would treat this model as a tool for ranking vehicle risk rather than a fully reliable breakdown prediction system.

## 4. Final Takeaway

This task helped me understand that completing a coding task is not just about making errors disappear.

It is also important to understand the existing code, check the changes, verify test results and question outputs that do not look correct.

Working with IBM Bob showed me how AI coding agents can speed up development, but their work still needs human review and independent verification.

I learned that trusting an agent is not the same as verifying its work.

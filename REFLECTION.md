# Module 14 reflection

In Module 13, I could log in and see a list of calculations. This time I wanted to know what happened to an individual record when I changed it. I used the calculation ID to follow one record from the dashboard to its details page, through an edit and back to the dashboard.

Changing the operation was the most interesting part. Each operation has its own SQLAlchemy subclass. If I reused the division object to calculate a multiplication result, it would still perform division. I used the factory to compute the new result and saved the operation, numbers and result together. I then loaded the record again so SQLAlchemy could select the correct subclass.

I tested this in Playwright by changing 20 divided by 4 to 7 times 6. I checked that the result was 42 after reloading the page and that the URL still identified the original calculation. I also checked that removing it left another calculation untouched. A second account could not use the first account's links to view or edit the record.

For deployment, I kept the browser dependencies in the test image and included both new templates in the runtime image. I gave Module 14 its own database and port so I could keep Module 13 available. The pipeline saves the browser screenshots and checks the runtime image before publishing it to Docker Hub.

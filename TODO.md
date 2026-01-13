1. try scrapping "https://oceanofanything.github.io/SalesCRM/" using ocr technology and extract all the text content from the webpage. ✅

2. save the extracted text content into an organized json file with appropriate key-value pairs. ✅
3. calculate the time taken to perform the scrapping and saving operations for a single lead. ✅
4. implement next steps to automate the scrapping process for multiple leads. there is a 5 second delay between each lead scrapping. ✅
5. fix the following error: ✅
```shell
Lead 5 completed in 10.47s (Scrape: 10.47s, Parse: 0.00s)
Traceback (most recent call last):
  File "G:\Freelancing\Software\CRM Scrapper\main.py", line 437, in <module>
    asyncio.run(main())
    ~~~~~~~~~~~^^^^^^^^
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\runners.py", line 195, in run
    return runner.run(main)
           ~~~~~~~~~~^^^^^^
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\runners.py", line 118, in run
    return self._loop.run_until_complete(task)
           ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\base_events.py", line 725, in run_until_complete
    return future.result()
           ~~~~~~~~~~~~~^^
  File "G:\Freelancing\Software\CRM Scrapper\main.py", line 398, in main
    all_leads_data = await scrape_multiple_leads(url, num_leads=NUM_LEADS, delay_seconds=DELAY_SECONDS)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "G:\Freelancing\Software\CRM Scrapper\main.py", line 377, in scrape_multiple_leads
    await p.__aexit__(None, None, None)
          ^^^^^^^^^^^
AttributeError: 'Playwright' object has no attribute '__aexit__'. Did you mean: '__init__'?
Exception ignored in: <function BaseSubprocessTransport.__del__ at 0x000002B255427880>
Traceback (most recent call last):
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\base_subprocess.py", line 130, in __del__
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\base_subprocess.py", line 107, in close
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\proactor_events.py", line 109, in close
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\base_events.py", line 833, in call_soon
  File "C:\Users\beast\AppData\Local\Programs\Python\Python313\Lib\asyncio\base_events.py", line 556, in _check_closed
RuntimeError: Event loop is closed
```
6. why we need the `scraped_content.txt` file when we are already saving the extracted data into a json file? can we skip creating that text file altogether?
7. try if gpu can be used as this line stated: Using CPU. Note: This module is much faster with a GPU.
8. i want a config.cfg file to store all the constants like url, num_leads, delay_seconds, output_json_file_name etc. so that i can easily change them without modifying the main code. plus there must be a way to define how many leads to scrape in the config file itself and enable gpu usage true/false.
9. make a .gitignore for this software
10. I want a minimal ui to view the scrapping progress and view the scraped data in a table format. the ui must have a start button to start the scrapping process and a stop button to stop it midway. also a status bar to show current lead being scrapped and time taken so far. finally a table to show the scraped data with columns for each key in the json file.
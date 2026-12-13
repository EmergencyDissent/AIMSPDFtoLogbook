# AIMSPDFtoLogbook
Code used to convert airline PDF AIMS extracted data into a useable spreadsheet.

Quick Setup Instructions

Install Python from python.org (tick "Add python.exe to PATH" during setup).

Open a terminal from a folder which contains both the 'aims_to_logbook.py' file you downloaded (from here) and your airline provided 'RosterHistory_....pdf', and run the below code once:

py -m pip install pypdf odfpy pandas openpyxl

(Optional) Open aims_to_logbook.py in Notepad and adjust the top settings block if you are a Captain (DEFAULT_ROLE = "PIC"), upgraded on a specific date (UPGRADE_DATE = "DD/MM/YYYY"), or want an Excel file (OUTPUT_FORMAT = "xlsx").

Then run:

py aims_to_logbook.py

It will automatically find your PDF and create <PDF_Name>_Logbook.ods in that same folder.

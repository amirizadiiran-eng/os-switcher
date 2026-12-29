OS SWITCHER 0.2

QUICK START: install Python, then double-click start.bat.

WINDOWS SETUP
1. Install Python 3.10 or newer from python.org (tick "Add to PATH").
2. For iPhone detection: install "Apple Devices" from the Microsoft Store, then run
   pip install pymobiledevice3
3. For Android detection: install Google's SDK Platform-Tools, add the folder to PATH,
   and turn on USB debugging on the phone.
4. In this folder run:  python app.py

PUT IT ON YOUR IPHONE (web app, not a native app)
1. Run:  python app.py --phone
   Allow Python on Private networks only if Windows asks.
2. Open the iPhone link it prints, in Safari, on the same Wi-Fi.
3. Tap Share, then Add to Home Screen.
It works only while the PC program is running. Downloads start on the PC.
The link contains your private key and travels over unencrypted HTTP, so use
--phone only on your home Wi-Fi.

A NATIVE IPHONE APP
This needs Apple signing. From Windows, one route is a cloud build service such as
Expo EAS with a paid Apple Developer Program membership and TestFlight. That is a
separate app still to be written, and iOS would not let it detect USB phones.

NOT BUILT YET
Scheduled update checks, general web search, live Android firmware listings,
per-model guides, recent-device history, settings, a Windows installer.

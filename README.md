# BioPhDTracker

A small desktop app for bioscience PhD applicants, with these sections:

- **Your Programs**: check off your own interview offers, acceptances and anything else, for any program. Programs you add here also go on both charts.
- **Interviews**: when interview invites usually arrive, and which are out this cycle.
- **Acceptances**: the same chart for acceptances.

## Download it

Get the file for your computer from the [download page](https://github.com/gywass/BioPhDTracker/releases/latest). There are versions for Windows, Mac and Linux.

## Open it

The app isn't registered with Apple or Microsoft, so a downloaded copy is blocked or questioned the first time.

- **Mac**: unzip and double-click BioPhDTracker. If it's blocked, go to System Settings > Privacy & Security and click Open Anyway. Choose the ARM file for Apple chips (M1 or newer) and the Intel file for older Macs.
- **Windows 10 or 11**: unzip and double-click BioPhDTracker. If a blue SmartScreen box appears, click More info, then Run anyway.
- **Linux**: unpack with `tar xf BioPhDTracker-Linux-Intel.tar.gz`, then run `./BioPhDTracker`. It opens in your web browser and quits shortly after you close the tab.

## Use it

- A program you add to a chart goes on both charts. Removing is separate for each section.
- **Add program**: search the list, or type any university and program yourself.
- **Refresh** on a row updates one program. **Refresh all** updates every program.
- **Click a program** to see every report, change its name, add other names for it, or enter your own invite date, acceptance date, deadline and notes.
- **Remove** (or the × beside a program on a chart) takes it off that section only. **Clear all** empties one section, after asking. **Undo** appears right after either one.
- **Save chart as image** puts a picture in your Downloads folder.
- **Spreadsheets**: applicants start new sheets each year. Paste the new links here.

## Where the information comes from

GradCafe posts, GradGossip's program pages, and two applicant-run Google Sheets. It does not read Reddit or sign in anywhere. Reports come from applicants and can be wrong.

GradCafe shows only its newest matching posts per search. The expected window spans the invite or acceptance dates reported in up to five recent cycles. Invites outside mid-November to mid-March, acceptances outside December to April, and posts that say to ignore their status, are left out.

If a website changes its layout, the app says which source it couldn't read and keeps your earlier data.

Your lists stay on your computer, in `programs.json`. A list from version 1 (PhD Interview Tracker) is copied over the first time you open this version.
Mac `~/Library/Application Support/BioPhDTracker`, Windows `%APPDATA%\BioPhDTracker`, Linux `~/.local/share/BioPhDTracker`.

## Build it

An app file has to be built on the kind of computer it will run on. `.github/workflows/build.yml` does this for Mac, Windows and Linux whenever the project is pushed to GitHub, and keeps the finished files under the run's Artifacts.

To build on your own computer, with Python 3.10 or newer, in this folder:

    pip install -r requirements.txt
    python build.py --check      (makes the app in the dist folder and tests it)

To run it without building, use `python app.py`. Run the tests with `python -m unittest discover -s tests`.

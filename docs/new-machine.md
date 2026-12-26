# Moving to a new computer

**On the old computer:** `./scripts/transfer/export.sh` writes `~/Desktop/booking-transfer.tgz` (your `.env`, database and uploaded files). It holds secrets: move it by AirDrop or USB, never through git or email.

**On the new computer:** install Docker Desktop and Git, then
```bash
git clone git@github.com:melissachang9/BookingSite.git && cd BookingSite
git checkout dashboard-ux-and-location-timezones
./scripts/transfer/setup-new-machine.sh /path/to/booking-transfer.tgz
```
Leave out the bundle path to get a fresh stack with demo data.

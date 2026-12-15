This data was download from:

https://github.com/maxmind/geoip-api-php/tree/master/tests


GeoIPCity-unknown-region.dat does not come from there. It is a hand-made
32-byte legacy GeoIP City (Rev1) database in which every IPv4 address
resolves to one record: country DK, region code "--", city "Testby".
GeoIP_region_name_by_code() returns NULL for a non-alphanumeric region
code with any region table, so the lookup has no region name.

Byte layout (numbers are 3-byte little-endian):

  0x00-0x05  search tree, one node: both pointers 2, i.e. the record at 0x07
  0x06       unused data byte (data offset 0 means "no record")
  0x07       country index 58 (DK)
  0x08-0x0a  region "--\0"
  0x0b-0x11  city "Testby\0"
  0x12       postal code "\0"
  0x13-0x15  latitude, (55.68 + 180) * 10000
  0x16-0x18  longitude, (12.57 + 180) * 10000
  0x19-0x1b  structure info marker 0xffffff
  0x1c       database type 2 (GEOIP_CITY_EDITION_REV1)
  0x1d-0x1f  number of segments, 1

Keep the country outside the US: for a US record libGeoIP reads metro and
area code from the three bytes after the longitude, which here are the
0xffffff marker.

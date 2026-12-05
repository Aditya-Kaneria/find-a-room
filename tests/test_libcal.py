from findaroom.libcal import parse_category_page, parse_grid

PAGE = """
<select class="form-control" name="lid" id="lid" aria-label="Location">
  <option value="692" selected="selected">Science Library</option>
  <option value="872" >Student Centre</option>
</select>
<select class="form-control" name="gid" id="gid" aria-label="Category">
  <option value="5420" >Single Study Pods</option>
  <option value="5421" selected="selected">Group Study</option>
  <option value="0" >Show All</option>
</select>
<script>
var springyPage = { locationId: 692, groupId: 5421, itemId: -1, isSeatBooking: 0, seatId: 0 };
var other = {
            searchFilters: {"302":{"id":302,"icon":"fa-plug","name":"Laptop\\/Device Charging Available"},"780":{"id":780,"icon":"fa-pencil-square-o","name":"Whiteboard"}},
            filterIds: [],
};
var resources = [];
resources.push({
    id: 'eid_18415',
    title: "De\\u0020Morgan\\u0020Group\\u0020Study\\u0020Pod (Capacity 4)",
    url: '/space/18415',
    eid: 18415,
    gid: 5421,
    lid: 692,
    grouping: 'Group\\u0020Study',
    hasInfo: 1,
    thumbnail: '',
    capacity: 4,
    filterIds: [302,689],
});
</script>
"""


def test_parse_category_page():
    page = parse_category_page(PAGE)
    assert page.category.id == 5421
    assert page.category.name == "Group Study"
    assert page.category.is_seat_booking is False
    assert [loc.id for loc in page.location_options] == [692, 872]
    assert [c for c, _ in page.category_options] == [5420, 5421]  # "Show All" dropped

    (space,) = page.spaces
    assert space.key == "e18415"
    assert space.name == "De Morgan Group Study Pod (Capacity 4)"
    assert space.capacity == 4
    assert space.grouping == "Group Study"
    assert space.filter_ids == (302, 689)
    assert space.url.endswith("/space/18415")
    assert page.features == {302: "Laptop/Device Charging Available", 780: "Whiteboard"}


def test_parse_seat_page_uses_seat_id():
    html = PAGE.replace("isSeatBooking: 0", "isSeatBooking: 1").replace(
        "eid: 18415,", "eid: 22068,\n    seatId: 173465,"
    )
    (space,) = parse_category_page(html).spaces
    assert space.key == "s173465"
    assert space.item_id == 173465


def test_parse_grid_statuses():
    slots = parse_grid(
        {
            "slots": [
                {"start": "2026-12-07 11:00:00", "end": "2026-12-07 11:30:00", "itemId": 1},
                {
                    "start": "2026-12-07 11:30:00",
                    "end": "2026-12-07 12:00:00",
                    "itemId": 1,
                    "className": "s-lc-eq-checkout",
                },
                {
                    "start": "2026-12-07 12:00:00",
                    "end": "2026-12-07 12:30:00",
                    "itemId": 1,
                    "className": "s-lc-eq-r-unavailable",
                },
            ]
        }
    )
    assert [s.status for s in slots] == ["free", "booked", "s-lc-eq-r-unavailable"]

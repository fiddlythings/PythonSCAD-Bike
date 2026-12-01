"""The 1:1 layout sheet PDF (FR-17, FR-20): page 1 side elevation, page 2 rear triangle."""

from scadbike import __version__
from scadbike.drawing.rear import rear_views
from scadbike.drawing.side import side_view
from scadbike.model import Frame
from scadbike.pdf.page import TitleBlock, layout_page
from scadbike.pdf.writer import render_pdf

# Title block labels for Frame.numbers (PRD 5.3), in display order. Lengths in mm.
NUMBER_LABELS = {
    "stack": "Stack",
    "reach": "Reach",
    "effective_top_tube": "Effective TT",
    "top_tube_slope": "TT slope (°)",
    "seat_tube_ctc": "Seat tube c-c",
    "down_tube_length": "Down tube length",
    "front_center": "Front centre",
    "wheelbase": "Wheelbase",
    "trail": "Trail",
    "bb_height": "BB height",
    "tube_length:top_tube": "Top tube length",
    "tube_length:seat_tube": "Seat tube length",
    "tube_length:head_tube": "Head tube length",
    # True 3D tube lengths; not the mid-plane CS and Fork dimensions on the drawing.
    "tube_length:chainstay_l": "Chainstay tube, true 3D",
    "tube_length:seat_stay_l": "Seat stay tube, true 3D",
    "tube_length:fork_blade_l": "Fork blade tube, true 3D",
    "tube_length:steerer": "Steerer length",
}
# Numbers that repeat another by definition, left out so each value is listed once: the
# down tube runs from the BB to the down tube/head tube joint, so its length is
# down_tube_length (PRD 5.3).
REPEATS = {"tube_length:down_tube": "down_tube_length"}


def title_numbers(numbers: dict[str, float]) -> dict[str, float]:
    """Every derived number, labelled. A right-side tube length is left out when it equals
    its left-side mirror (PRD 5.4), and so is a number in REPEATS; a number without a
    label keeps its key as label."""
    out = {}
    for key, value in numbers.items():
        if key in REPEATS:
            continue
        mirror = key.removesuffix("_r") + "_l"
        if key.endswith("_r") and abs(numbers.get(mirror, float("nan")) - value) < 1e-9:
            continue
        out[NUMBER_LABELS.get(key, key)] = value
    order = list(NUMBER_LABELS.values())
    return dict(sorted(out.items(), key=lambda kv: order.index(kv[0])
                       if kv[0] in order else len(order)))


def make_pdf(frame: Frame, values: dict, today: str) -> bytes:
    """The layout sheet for a solved frame: page 1 side elevation, page 2 rear triangle
    (plan and true-length stays), each with the title block. Sizes the Frame does not
    carry (BB shell, O.L.D., dropout thickness) come from the design's values."""
    title = TitleBlock(
        design_name=values["design_name"],
        date=today,
        layout=frame.layout,
        version=__version__,
        numbers=title_numbers(frame.numbers),
    )
    side = side_view(frame, bb_shell_od=values["bb_shell_od"])
    rear = rear_views(frame, rear_old=values["rear_old"],
                      dropout_thickness=values["dropout_thickness"],
                      bb_shell_od=values["bb_shell_od"], bb_shell_width=values["bb_shell_width"])
    return render_pdf([layout_page([side], title), layout_page(rear, title)])

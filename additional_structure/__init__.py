"""Additional structure for the hull: deck, transom, bow closure and watertight solid (bow_hole)."""


def refresh_all(doc=None):
    """Rebuild deck and transom plate after the hull was edited (called when the hull panel closes)."""
    from additional_structure import deck, transom
    deck.refresh(doc)        # deck, cut off aft of the transom if there is one
    transom.refresh(doc)     # transom plate between hull and deck
    try:
        from additional_structure import bow_hole
        bow_hole.refresh(doc)    # bow plate (the solid is not rebuilt automatically)
    except ImportError:
        pass

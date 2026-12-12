section Section1;
shared reservations =
    #table(
        type table [booking_id = text, equipment = text, status = text],
        {
            {"R-01", "Solo kayak", "confirmed"},
            {"R-02", "Trail bike", "cancelled"},
            {"R-03", "Two-person tent", "confirmed"}
        }
    );

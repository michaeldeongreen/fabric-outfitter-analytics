section Section1;
shared gear_sales =
    #table(
        type table [line_id = text, gear = text, units = number, unit_price_cents = number],
        {
            {"S-01", "Dry bag", 2, 2750},
            {"S-02", "Headlamp", 1, 4300},
            {"S-03", "Repair patch", 2, 775}
        }
    );

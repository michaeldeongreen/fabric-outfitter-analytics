section Section1;
shared equipment_maintenance =
    #table(
        type table [work_order = text, status = text, cost_cents = number],
        {
            {"M-01", "completed", 6400},
            {"M-02", "scheduled", 12000},
            {"M-03", "completed", 3100}
        }
    );

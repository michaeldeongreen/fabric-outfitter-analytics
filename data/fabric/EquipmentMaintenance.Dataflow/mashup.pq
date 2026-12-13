section Section1;
[DataDestinations = {[Definition = [Kind = "Reference", QueryName = "equipment_maintenance_DataDestination", IsNewTarget = true], Settings = [Kind = "Automatic", TypeSettings = [Kind = "Table"]]]}]
shared equipment_maintenance = let
    Source = Sql.Database("sql-fabric-outfitter-wus3-b506.database.windows.net", "sqldb-outfitter-dev"),
    Navigation = Source{[Schema = "dbo", Item = "equipment_maintenance"]}[Data],
    Typed = Table.TransformColumnTypes(Navigation, {{"work_order", type text}, {"status", type text}, {"cost_cents", Int64.Type}})
in
    Typed;
shared equipment_maintenance_DataDestination = let
    Source = Lakehouse.Contents([HierarchicalNavigation = null, CreateNavigationProperties = false, EnableFolding = false]),
    Workspace = Source{[workspaceId = "4e0cd57d-6b72-4c10-95fa-0bc052405022"]}[Data],
    Lakehouse = Workspace{[lakehouseId = "881333ea-e30b-46a3-a46b-7e04d796fa98"]}[Data],
    Destination = Lakehouse{[Id = "equipment_maintenance", ItemKind = "Table"]}?[Data]?
in
    Destination;

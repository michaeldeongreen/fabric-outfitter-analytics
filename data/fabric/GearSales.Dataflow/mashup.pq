section Section1;
[DataDestinations = {[Definition = [Kind = "Reference", QueryName = "gear_sales_DataDestination", IsNewTarget = true], Settings = [Kind = "Automatic", TypeSettings = [Kind = "Table"]]]}]
shared gear_sales = let
    Source = Sql.Database("sql-fabric-outfitter-wus3-b506.database.windows.net", "sqldb-outfitter-dev"),
    Navigation = Source{[Schema = "dbo", Item = "gear_sales"]}[Data],
    Typed = Table.TransformColumnTypes(Navigation, {{"line_id", type text}, {"gear", type text}, {"units", Int64.Type}, {"unit_price_cents", Int64.Type}})
in
    Typed;
shared gear_sales_DataDestination = let
    Source = Lakehouse.Contents([HierarchicalNavigation = null, CreateNavigationProperties = false, EnableFolding = false]),
    Workspace = Source{[workspaceId = "4e0cd57d-6b72-4c10-95fa-0bc052405022"]}[Data],
    Lakehouse = Workspace{[lakehouseId = "881333ea-e30b-46a3-a46b-7e04d796fa98"]}[Data],
    Destination = Lakehouse{[Id = "gear_sales", ItemKind = "Table"]}?[Data]?
in
    Destination;

@description('Globally unique SQL logical server name.')
param serverName string

@description('Entra administrator display name and object ID.')
param administratorLogin string
param administratorObjectId string

@description('Use Disabled for initial provisioning, then SecuredByPerimeter after association.')
@allowed([
  'Disabled'
  'SecuredByPerimeter'
])
param publicNetworkAccess string = 'Disabled'

@allowed([
  'westus3'
])
param location string = 'westus3'

resource server 'Microsoft.Sql/servers@2025-01-01' = {
  name: serverName
  location: location
  properties: {
    version: '12.0'
    minimalTlsVersion: '1.2'
    publicNetworkAccess: publicNetworkAccess
    administrators: {
      administratorType: 'ActiveDirectory'
      principalType: 'User'
      azureADOnlyAuthentication: true
      login: administratorLogin
      sid: administratorObjectId
      tenantId: tenant().tenantId
    }
  }
}

resource databases 'Microsoft.Sql/servers/databases@2025-01-01' = [for stage in [
  'dev'
  'test'
]: {
  parent: server
  name: 'sqldb-outfitter-${stage}'
  location: location
  sku: {
    name: 'GP_S_Gen5_2'
    tier: 'GeneralPurpose'
    family: 'Gen5'
    capacity: 2
  }
  properties: {
    useFreeLimit: true
    freeLimitExhaustionBehavior: 'AutoPause'
    requestedBackupStorageRedundancy: 'Local'
  }
}]

resource perimeter 'Microsoft.Network/networkSecurityPerimeters@2024-07-01' = {
  name: 'nsp-outfitter-sql'
  location: location
}

resource profile 'Microsoft.Network/networkSecurityPerimeters/profiles@2024-07-01' = {
  parent: perimeter
  name: 'fabric-source'
}

// Service-tag rules for SQL in a network security perimeter are a preview capability.
resource fabricAccess 'Microsoft.Network/networkSecurityPerimeters/profiles/accessRules@2024-07-01' = {
  parent: profile
  name: 'FabricDataflowGen2'
  properties: {
    direction: 'Inbound'
    serviceTags: [
      'PowerQueryOnline'
      'DataFactory.WestUS3'
      'PowerBI.WestUS3'
    ]
  }
}

resource association 'Microsoft.Network/networkSecurityPerimeters/resourceAssociations@2024-07-01' = {
  parent: perimeter
  name: 'outfitter-sql'
  properties: {
    accessMode: 'Enforced'
    privateLinkResource: {
      id: server.id
    }
    profile: {
      id: profile.id
    }
  }
}

output sqlServer string = server.properties.fullyQualifiedDomainName

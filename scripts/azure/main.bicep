@description('Azure region for the demo. Keep the default close to the reviewers.')
param location string = resourceGroup().location

@description('Container App name; the ACA environment is kept stable for a stable FQDN.')
param appName string = 'staffloop-demo'

@description('Azure Container Apps environment name.')
param environmentName string = 'staffloop-demo-env'

@description('Digest-pinned StaffLoop image, e.g. ghcr.io/dkovalchuk/staffloop@sha256:...')
param image string

@description('Ephemeral PostgreSQL image for the sidecar.')
param postgresImage string = 'postgres:16'

@description('PostgreSQL user and database for the demo.')
param postgresUser string = 'staffloop'
param postgresDb string = 'staffloop'

@description('Storage account for the always-available waiting page.')
param storageAccountName string = 'ststaffloopdemo'

@secure()
param databaseUrl string

@secure()
param appSecretKey string

@secure()
param postgresPassword string

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    accessTier: 'Hot'
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    staticWebsite: {
      enabled: true
      indexDocument: 'index.html'
      errorDocument: 'index.html'
    }
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: environmentName
  location: location
  properties: {}
}

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: appName
  location: location
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        allowInsecure: false
        traffic: [
          {
            latestRevision: true
            weight: 100
          }
        ]
      }
      secrets: [
        {
          name: 'database-url'
          value: databaseUrl
        }
        {
          name: 'secret-key'
          value: appSecretKey
        }
        {
          name: 'postgres-password'
          value: postgresPassword
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'app'
          image: image
          command: [
            'python'
            '-m'
            'staffloop.bootstrap.coldstart'
          ]
          env: [
            {
              name: 'APP_ENV'
              value: 'staging'
            }
            {
              name: 'DEMO_MODE'
              value: '1'
            }
            {
              name: 'OFFLINE'
              value: '1'
            }
            {
              name: 'LOG_LEVEL'
              value: 'INFO'
            }
            {
              name: 'LOG_FORMAT'
              value: 'json'
            }
            {
              name: 'BUSINESS_TIMEZONE'
              value: 'Europe/Chisinau'
            }
            {
              name: 'WAIT_PAGE_URL'
              value: storage.properties.primaryEndpoints.web
            }
            {
              name: 'DATABASE_URL'
              secretRef: 'database-url'
            }
            {
              name: 'SECRET_KEY'
              secretRef: 'secret-key'
            }
          ]
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          probes: [
            {
              type: 'startup'
              httpGet: {
                path: '/healthz'
                port: 8000
                scheme: 'HTTP'
              }
              initialDelaySeconds: 1
              periodSeconds: 5
              timeoutSeconds: 3
              failureThreshold: 60
            }
            {
              type: 'readiness'
              httpGet: {
                path: '/healthz'
                port: 8000
                scheme: 'HTTP'
              }
              initialDelaySeconds: 2
              periodSeconds: 5
              timeoutSeconds: 3
              failureThreshold: 3
            }
            {
              type: 'liveness'
              httpGet: {
                path: '/healthz'
                port: 8000
                scheme: 'HTTP'
              }
              initialDelaySeconds: 10
              periodSeconds: 10
              timeoutSeconds: 3
              failureThreshold: 3
            }
          ]
        }
        {
          name: 'db'
          image: postgresImage
          env: [
            {
              name: 'POSTGRES_USER'
              value: postgresUser
            }
            {
              name: 'POSTGRES_DB'
              value: postgresDb
            }
            {
              name: 'POSTGRES_PASSWORD'
              secretRef: 'postgres-password'
            }
          ]
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          probes: [
            {
              type: 'readiness'
              tcpSocket: {
                port: 5432
              }
              initialDelaySeconds: 5
              periodSeconds: 5
              timeoutSeconds: 3
              failureThreshold: 3
            }
            {
              type: 'liveness'
              tcpSocket: {
                port: 5432
              }
              initialDelaySeconds: 15
              periodSeconds: 15
              timeoutSeconds: 3
              failureThreshold: 3
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [
          {
            name: 'http'
            http: {
              metadata: {
                concurrentRequests: '10'
              }
            }
          }
        ]
      }
    }
  }
}

output appFqdn string = app.properties.configuration.ingress.fqdn
output waitPageUrl string = storage.properties.primaryEndpoints.web
output storageAccountName string = storage.name

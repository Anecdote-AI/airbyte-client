import time
from datetime import datetime, timedelta
from typing import Mapping, Any, List, Optional, Tuple

import requests

from airbyte_client.client import Base, Client


class Helper(Base):

    def _parse_discover_schema_error(self, data: Mapping[str, Any]) -> Mapping[str, Any]:
        """Parse specific error patterns from discover schema response and return appropriate error messages."""
        
        # Check if there's job info with failure reason
        if 'jobInfo' in data and 'failureReason' in data['jobInfo']:
            failure_reason = data['jobInfo']['failureReason']
            internal_message = failure_reason.get('internalMessage', '')
            
            # Check for date format errors
            if 'time data' in internal_message and 'does not match format' in internal_message:
                # Extract the problematic date and expected format from the error
                if '%Y-%m-%dT%H:%M:%SZ' in internal_message:
                    return {
                        'error_code': 400,
                        'error_str': 'Invalid date format: start_date must be in ISO format (YYYY-MM-DDTHH:MM:SSZ), e.g., "2021-01-01T00:00:00Z"'
                    }
                else:
                    return {
                        'error_code': 400,
                        'error_str': f'Date format error: {internal_message}'
                    }
            
            # Check for authentication errors
            if 'auth' in internal_message.lower() or 'token' in internal_message.lower() or 'credential' in internal_message.lower():
                return {
                    'error_code': 401,
                    'error_str': f'Authentication error: {internal_message}'
                }
            
            # Check for configuration errors
            if 'config' in internal_message.lower():
                return {
                    'error_code': 400,
                    'error_str': f'Configuration error: {internal_message}'
                }
            
            # Check for connection errors
            if 'connection' in internal_message.lower() or 'network' in internal_message.lower() or 'timeout' in internal_message.lower():
                return {
                    'error_code': 503,
                    'error_str': f'Connection error: {internal_message}'
                }
            
            # Return the internal message if available but no specific pattern matched
            if internal_message:
                return {
                    'error_code': 500,
                    'error_str': f'Connector error: {internal_message}'
                }
        
        # Check for logs with error messages
        if 'logs' in data and 'events' in data['logs']:
            for event in data['logs']['events']:
                if event.get('level') == 'error':
                    error_message = event.get('message', '')
                    if 'time data' in error_message and 'does not match format' in error_message:
                        if '%Y-%m-%dT%H:%M:%SZ' in error_message:
                            return {
                                'error_code': 400,
                                'error_str': 'Invalid date format: start_date must be in ISO format (YYYY-MM-DDTHH:MM:SSZ), e.g., "2021-01-01T00:00:00Z"'
                            }
        
        # Default generic error if no specific pattern is found
        return {
            'error_code': 500,
            'error_str': 'Internal error: no streams in Airbyte discover schema response. Please, retry later'
        }

    def workspace_create_safe(self, name: str, email: Optional[str] = None, webhook_url: Optional[str] = None) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.workspaces().list()
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte workspaces'}

        for workspace in response.json()['workspaces']:
            if (workspace['name'] == name) or (workspace['slug'] == name):
                return response, {'error_code': 409, 'error_str': f'Project name {name} already exists'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.workspaces().create(name, email, webhook_url)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to create Airbyte workspace'}

        return response, None

    def workspace_delete_safe(self, workspace_id: str) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.workspaces().list()
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte workspaces'}
        found = False
        for workspace in response.json()['workspaces']:
            if workspace['workspaceId'] == workspace_id:
                found = True
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Workspace ID {workspace_id} was not found'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        if len(response.json()['connections']) != 0:
            return response, {'error_code': 424,
                              'error_str': f'Workspace ID {workspace_id} still has active connections, so cannot be deleted'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.destinations().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte destinations'}
        if len(response.json()['destinations']) != 0:
            return response, {'error_code': 424,
                              'error_str': f'Workspace ID {workspace_id} still has active destinations, so cannot be deleted'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.sources().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte sources'}
        if len(response.json()['sources']) != 0:
            return response, {'error_code': 424,
                              'error_str': f'Workspace ID {workspace_id} still has active sources, so cannot be deleted'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.workspaces().delete(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to delete Airbyte workspace'}
        return response, None

    def source_create_safe(
            self, workspace_id: str, source_definition_id: str,
            name: str, connection_configuration: Mapping[str, Any]
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.sources().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte sources'}
        for source in response.json()['sources']:
            if source['name'] == name:
                return response, {'error_code': 409, 'error_str': f'Source name {name} already exists'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        self.airbyte_client.source_definitions().grant_definition(workspace_id, source_definition_id)

        flag = False
        err = None
        for i in range(self.max_retries):
            time.sleep(self.timeout_between_requests_ms / 1000.0)
            response = self.airbyte_client.scheduler().sources_check_connection(
                workspace_id, source_definition_id, connection_configuration)
            if not response.ok:
                err = {'error_code': 500, 'error_str': 'Internal error: unable to check Airbyte source parameters'}
                print(i, err)
                continue
            data = response.json()
            if 'status' not in data:
                print(data)
                err = {'error_code': 500,
                       'error_str': 'Internal error: no status in Airbyte source check connection response. Please, retry later'}
                print(i, err)
                continue
            if data['status'] != 'succeeded':
                print(data)
                err = {'error_code': 400, 'error_str': 'Source has incorrect configuration'}
                print(i, err)
                continue
            flag = True
            err = None
            break

        if not flag:
            return None, err

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.sources().create(
            workspace_id, source_definition_id,
            name, connection_configuration
        )
        if not response.ok:
            return response, {'error_code': 500,
                              'error_str': 'Internal error: unable to create Airbyte source'}
        return response, None

    def source_delete_safe(self, workspace_id: str, source_id: str) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.sources().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte sources'}
        found = False
        for src in response.json()['sources']:
            if src['sourceId'] == source_id:
                found = True
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Source ID {source_id} was not found'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        for connection in response.json()['connections']:
            if connection['sourceId'] == source_id:
                return response, {'error_code': 424,
                                  'error_str': f'Source ID {source_id} still is used in active connection, so cannot be deleted'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.sources().delete(source_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to delete Airbyte source'}
        return response, None

    def destination_create_safe(
            self, workspace_id: str, destination_definition_id: str,
            name: str, connection_configuration: Mapping[str, Any]
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.destinations().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte destinations'}
        for destination in response.json()['destinations']:
            if destination['name'] == name:
                return response, {'error_code': 409, 'error_str': f'Destination name {name} already exists'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        self.airbyte_client.destination_definitions().grant_definition(workspace_id, destination_definition_id)

        flag = False
        err = None
        for i in range(self.max_retries):
            time.sleep(self.timeout_between_requests_ms / 1000.0)
            response = self.airbyte_client.scheduler().destinations_check_connection(
                workspace_id, destination_definition_id, connection_configuration)
            if not response.ok:
                err = {'error_code': 500,
                       'error_str': 'Internal error: unable to check Airbyte destination parameters'}
                print(i, err)
                continue
            data = response.json()
            if 'status' not in data:
                print(data)
                err = {'error_code': 500,
                       'error_str': 'Internal error: no status in Airbyte destination check connection response. Please, retry later'}
                print(i, err)
                continue
            if data['status'] != 'succeeded':
                print(data)
                err = {'error_code': 400, 'error_str': 'Destination has incorrect configuration'}
                print(i, err)
                continue
            flag = True
            err = None
            break

        if not flag:
            return None, err

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.destinations().create(
            workspace_id, destination_definition_id,
            name, connection_configuration
        )
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to create Airbyte destination'}
        return response, None

    def destination_delete_safe(self, workspace_id: str, destination_id: str) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.destinations().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte destinations'}
        found = False
        for src in response.json()['destinations']:
            if src['destinationId'] == destination_id:
                found = True
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Destination ID {destination_id} was not found'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        for connection in response.json()['connections']:
            if connection['destinationId'] == destination_id:
                return response, {'error_code': 424,
                                  'error_str': f'Destination ID {destination_id} still is used in active connection, so cannot be deleted'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.destinations().delete(destination_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to delete Airbyte destination'}
        return response, None

    def connection_create_safe(
            self, workspace_id: str, name: str, namespace_definition: str, namespace_format: str,
            prefix: str, source_id: str, destination_id: str,
            streams: List[Mapping[str, Any]], status: str, operation_ids: Optional[List[str]] = None,
            schedule: Optional[Mapping[str, Any]] = None, schedule_type: Optional[str] = None,
            schedule_data: Optional[Mapping[str, Any]] = None,
            resource_requirements: Optional[Mapping[str, Any]] = None,
            source_catalog_id: Optional[str] = None
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        for connection in response.json()['connections']:
            if connection['name'] == name:
                return response, {'error_code': 409, 'error_str': f'Connection name {name} already exists'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.connections().create(
            name, namespace_definition, namespace_format,
            prefix, source_id, destination_id,
            streams, status, operation_ids,
            schedule, schedule_type, schedule_data,
            resource_requirements, source_catalog_id
        )
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to create Airbyte connection'}
        return response, None

    def connection_delete_safe(self, workspace_id: str, connection_id: str) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        found = False
        for connection in response.json()['connections']:
            if connection['connectionId'] == connection_id:
                found = True
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Connection ID {connection_id} was not found'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.connections().delete(connection_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to delete Airbyte connection'}
        return response, None

    def connection_create_safe_full(
            self, workspace_id: str, name: str, namespace_definition: str, namespace_format: str, prefix: str,
            source_definition_id: str, source_configuration: Mapping[str, Any],
            destination_definition_id: str, destination_configuration: Mapping[str, Any],
            streams_configuration: Mapping[str, Any], status: str, operation_ids: Optional[List[str]] = None,
            schedule: Optional[Mapping[str, Any]] = None, schedule_type: Optional[str] = None,
            schedule_data: Optional[Mapping[str, Any]] = None,
            resource_requirements: Optional[Mapping[str, Any]] = None
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        print("1")
        response, error_map = self.source_create_safe(
            workspace_id, source_definition_id,
            name, source_configuration
        )
        if error_map is not None:
            return response, error_map
        source_id = response.json()['sourceId']
        print("2")
        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response, error_map = self.destination_create_safe(
            workspace_id, destination_definition_id,
            name, destination_configuration)
        if error_map is not None:
            self.source_delete_safe(workspace_id, source_id)
            return response, error_map
        destination_id = response.json()['destinationId']
        print("3")

        streams = []
        source_catalog_id = 'todo'

        flag = False
        err = None
        for i in range(self.max_retries):
            time.sleep(self.timeout_before_schema_discovery_ms / 1000.0)
            response = self.airbyte_client.sources().discover_schema(source_id, disable_cache=False)
            if not response.ok:
                err = {'error_code': 500, 'error_str': 'Internal error: unable to discover Airbyte schema'}
                print(i, err)
                continue
            data = response.json()
            if ('catalog' not in data) or ('streams' not in data['catalog']):
                # print(data)
                # Check for specific error patterns in the response
                err = self._parse_discover_schema_error(data)
                print(i, err)
                continue

            streams = data['catalog']['streams']
            for s in streams:
                s['config']['selected'] = False

                stream_configuration = streams_configuration.get(s['stream']['name'])
                if stream_configuration is None:
                    continue
                if stream_configuration.get('selectedFields'):
                    s['config']['selectedFields'] = stream_configuration['selectedFields']
                    s['config']['fieldSelectionEnabled'] = True
                s['config']['syncMode'] = stream_configuration['syncMode']
                s['config']['destinationSyncMode'] = stream_configuration['destinationSyncMode']
                s['config']['selected'] = True
            source_catalog_id = response.json()['catalogId']

            flag = True
            err = None
            break

        if not flag:
            self.destination_delete_safe(workspace_id, destination_id)
            self.source_delete_safe(workspace_id, source_id)
            return None, err

        print("4")
        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response, error_map = self.connection_create_safe(
            workspace_id, name, namespace_definition, namespace_format,
            prefix, source_id, destination_id,
            streams, status, operation_ids,
            schedule, schedule_type, schedule_data,
            resource_requirements,
            source_catalog_id
        )
        if error_map is not None:
            self.destination_delete_safe(workspace_id, destination_id)
            self.source_delete_safe(workspace_id, source_id)
            return response, error_map
        print("5")
        return response, None

    def connection_delete_safe_full(self, workspace_id: str, connection_id: str) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.connections().get(connection_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to get Airbyte connection'}
        destination_id = response.json()['destinationId']
        source_id = response.json()['sourceId']

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response, error_map = self.connection_delete_safe(workspace_id, connection_id)
        if error_map is not None:
            return response, error_map

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response, error_map = self.destination_delete_safe(workspace_id, destination_id)
        if error_map is not None:
            return response, error_map

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response, error_map = self.source_delete_safe(workspace_id, source_id)
        if error_map is not None:
            return response, error_map
        return response, None


class AnecdoteConnection(Helper):
    def __init__(
            self, airbyte_client: Client, name: str, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(airbyte_client)

        self.name = name

        self.source_definition_id = source_definition_id
        self.destination_definition_id = destination_definition_id

        self.destination_configuration = {
            's3_bucket_name': s3_bucket_name,
            's3_bucket_path': 'todo',
            's3_bucket_region': s3_bucket_region,
            'format': s3_format,
        }

        if s3_access_key_id is not None:
            self.destination_configuration['access_key_id'] = s3_access_key_id
        if s3_secret_access_key is not None:
            self.destination_configuration['secret_access_key'] = s3_secret_access_key
        if s3_endpoint is not None:
            self.destination_configuration['s3_endpoint'] = s3_endpoint
        if s3_path_format is not None:
            self.destination_configuration['s3_path_format'] = s3_path_format
        if s3_file_name_pattern is not None:
            self.destination_configuration['s3_file_name_pattern'] = s3_file_name_pattern

        self.schedule = schedule

    @staticmethod
    def pass_through(source_configuration: dict, passed_through: Mapping[str, Any]) -> None:
        """Add to a source's configuration the settings enable() was given beyond the ones it names.

        A connector's new plain setting then needs no change here: the caller sends it under the name
        the connector's spec gives it. A setting given as None is left out, so the spec's own default
        applies (a null would override it); False and 0 are values and pass.

        Renames and built objects stay in each enable(). A key it built is never overwritten: the call
        is refused instead. Nothing is checked against the spec here: which settings a source type may
        get is the caller's to decide.
        """
        given = {key: value for key, value in passed_through.items() if value is not None}
        built = sorted(set(given) & set(source_configuration))
        if built:
            raise ValueError(f"settings enable() builds itself, not passed through: {', '.join(built)}")
        source_configuration.update(given)

    @staticmethod
    def __transform_name(name: str) -> str:
        return name.lower().replace(' ', '-').replace('\t', '-') \
            .replace('\n', '-').replace('\r', '-').replace('_', '-')

    def connect(
            self, workspace_id: str, customer_name: str, ind: int,
            source_configuration: Mapping[str, Any],
            streams_configuration: Mapping[str, Any]
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        name = self.__transform_name(self.name)
        customer_name = self.__transform_name(customer_name)

        self.destination_configuration['s3_bucket_path'] = \
            'source-name={}/customer-name={}/source-index={}'.format(
                name, customer_name, ind
            )

        response, error_map = self.connection_create_safe_full(
            workspace_id, self.name + ' | ' + str(ind),
            'destination', '${SOURCE_NAMESPACE}', '',
            self.source_definition_id, source_configuration,
            self.destination_definition_id, self.destination_configuration,
            streams_configuration,
            'active',
            schedule=self.schedule
        )
        return response, error_map

    def update_schedule(
            self, workspace_id: str, customer_name: str, ind: int,
            schedule_type: str = 'manual', schedule_data: Optional[Mapping[str, Any]] = None
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        found = False
        connection_id = None
        name = self.name + ' | ' + str(ind)
        for connection in response.json()['connections']:
            if connection['name'] == name:
                found = True
                connection_id = connection['connectionId']
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Connection ID {name} was not found'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.connections().update(
            connection_id, schedule_type=schedule_type, schedule_data=schedule_data)
        if not response.ok:
            return response, {'error_code': 500,
                              'error_str': 'Internal error: unable to update Airbyte connections schedule'}
        return response, None

    def run_sync_job(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        found = False
        connection_id = None
        name = self.name + ' | ' + str(ind)
        for connection in response.json()['connections']:
            if connection['name'] == name:
                found = True
                connection_id = connection['connectionId']
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Connection name {name} was not found'}

        flag = False
        err = None
        for i in range(self.max_retries):
            time.sleep(self.timeout_between_requests_ms / 1000.0)
            response = self.airbyte_client.connections().sync(connection_id)
            if not response.ok:
                err = {'error_code': 500, 'error_str': 'Internal error: unable to trigger Airbyte connection sync'}
                continue
            flag = True
            err = None
            break

        if not flag:
            return None, err

        return response, None

    def get_last_sync_job_info(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        found = False
        connection_id = None
        name = self.name + ' | ' + str(ind)
        for connection in response.json()['connections']:
            if connection['name'] == name:
                found = True
                connection_id = connection['connectionId']
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Connection name {name} was not found'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response = self.airbyte_client.jobs().get_last_replication_job(connection_id)
        if not response.ok:
            return response, {'error_code': 500,
                              'error_str': 'Internal error: unable to get last Airbyte replication job'}
        return response, None

    def disconnect(self, workspace_id: str, ind: int) -> Tuple[
        Optional[requests.Response], Optional[Mapping[str, Any]]]:
        response = self.airbyte_client.connections().list(workspace_id)
        if not response.ok:
            return response, {'error_code': 500, 'error_str': 'Internal error: unable to list Airbyte connections'}
        found = False
        connection_id = None
        name = self.name + ' | ' + str(ind)
        for connection in response.json()['connections']:
            if connection['name'] == self.name + ' | ' + str(ind):
                found = True
                connection_id = connection['connectionId']
                break
        if not found:
            return response, {'error_code': 404, 'error_str': f'Connection name {name} was not found'}

        time.sleep(self.timeout_between_requests_ms / 1000.0)
        response, error_map = self.connection_delete_safe_full(workspace_id, connection_id)
        return response, error_map


class AnecdoteSurveys(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Anecdote Surveys', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, project_id: int, admin_psk: str,
            base_url: str = 'https://api.anecdoteai.com', start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%d')

        source_configuration = {
            'project_id': project_id,
            'admin_psk': admin_psk,
            'base_url': base_url,
            'start_date': start_date,
        }

        streams_configuration = {
            'responses': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'surveys': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)

class ApifyFacebookPosts(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Apify Facebook Posts', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int,
            apify_token: str, start_urls: List[str],
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%d')

        source_configuration = {
            'apify_token': apify_token,
            'start_urls': start_urls,
            'start_date': start_date,
        }

        streams_configuration = {
            'posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)

class ApifyInstagramPosts(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Apify Instagram Posts', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int,
            apify_token: str, start_urls: List[str],
            start_date: Optional[str] = None, collect_comments: Optional[bool] = None,
            posts_limit: Optional[int] = None, max_comments_per_post: Optional[int] = None,
            backfill_comments_limit: Optional[int] = None, comment_fetch_safety: Optional[str] = None,
            post_lookback_days: Optional[int] = None, include_nested_comments: Optional[bool] = None,
            include_reels_feed: Optional[bool] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%d')

        source_configuration = {
            'apify_token': apify_token,
            'start_urls': start_urls,
            'start_date': start_date,
        }

        # Left out when not given so the connector spec's own default applies, rather
        # than overwriting it with a null. `is not None` rather than truthiness: False
        # and 0 are meaningful here (comments off, no first-sight backfill).
        optional_configuration = {
            'collect_comments': collect_comments,
            'posts_limit': posts_limit,
            'max_comments_per_post': max_comments_per_post,
            'backfill_comments_limit': backfill_comments_limit,
            'comment_fetch_safety': comment_fetch_safety,
            'post_lookback_days': post_lookback_days,
            'include_nested_comments': include_nested_comments,
            'include_reels_feed': include_reels_feed,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        streams_configuration = {
            'posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)

class ApifyTwitterMentions(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Apify Twitter Mentions', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, apify_token: str, mentions: List[str],
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%d')

        source_configuration = {
            'apify_token': apify_token,
            'mentions': mentions,
            'start_date': start_date,
        }

        streams_configuration = {
            'tweets': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class AppStoreAMP(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'App Store AMP', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, app_name: str, app_id: str,
            countries: Optional[Mapping[str, Any]] = None, start_date: Optional[str] = None,
            timeout_milliseconds: Optional[int] = None, max_reviews_per_request: Optional[int] = None,
            proxy_config: Optional[Mapping[str, Any]] = None, country: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if countries is None:
            countries = {'type': 'all'}
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'app_name': app_name,
            'app_id': app_id,
            'countries': countries,
            'start_date': start_date
        }
        if country is not None:
            source_configuration['country'] = country

        if timeout_milliseconds is not None:
            source_configuration['timeout_milliseconds'] = timeout_milliseconds
        if max_reviews_per_request is not None:
            source_configuration['max_reviews_per_request'] = max_reviews_per_request

        if country is not None:
            source_configuration['country'] = country

        if not proxy_config:
            streams_configuration = {
                'reviews': {
                    'syncMode': 'full_refresh',
                    'destinationSyncMode': 'overwrite',
                }
            }
        else:
            streams_configuration = {
                'reviews_proxy': {
                    'syncMode': 'full_refresh',
                    'destinationSyncMode': 'overwrite',
                }
            }
            source_configuration['zyte_api_key'] = proxy_config['zyte_api_key']

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class AppStoreRSS(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'App Store RSS', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, app_name: str, app_id: str,
            countries: Optional[Mapping[str, Any]] = None, start_date: Optional[str] = None,
            timeout_milliseconds: Optional[int] = None,
            proxy_config: Optional[Mapping[str, Any]] = None, country: Optional[str] = None,
            lookback_days: Optional[int] = None, empty_feed_retries: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if countries is None:
            countries = {'type': 'all'}
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'app_name': app_name,
            'app_id': app_id,
            'countries': countries,
            'start_date': start_date
        }
        if country is not None:
            source_configuration['country'] = country
        if timeout_milliseconds is not None:
            source_configuration['timeout_milliseconds'] = timeout_milliseconds
        # source-app-store-rss 2.0.x: omitted when not given so the spec defaults (7 / 2) apply.
        if lookback_days is not None:
            source_configuration['lookback_days'] = lookback_days
        if empty_feed_retries is not None:
            source_configuration['empty_feed_retries'] = empty_feed_retries

        if not proxy_config:
            streams_configuration = {
                'reviews': {
                    'syncMode': 'incremental',
                    'destinationSyncMode': 'append',
                }
            }
        else:
            streams_configuration = {
                'reviews_proxy': {
                    'syncMode': 'incremental',
                    'destinationSyncMode': 'append',
                }
            }
            source_configuration['zyte_api_key'] = proxy_config['zyte_api_key']

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class BookingReviews(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        # 'Booking Reviews' lowercases to the 'booking-reviews' S3 partition that
        # anecdote-pipeline keys its preprocessor on — renaming this moves the data
        # somewhere the pipeline does not look.
        super().__init__(
            airbyte_client, 'Booking Reviews', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, start_urls: List[str], apify_token: str,
            start_date: Optional[str] = None, max_reviews_per_hotel: Optional[int] = None,
            review_scores: Optional[List[str]] = None, sort_reviews_by: Optional[str] = None,
            lookback_days: Optional[int] = None, urls_per_run: Optional[int] = None,
            parallel_runs: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'start_urls': start_urls,
            'apify_token': apify_token,
            'start_date': start_date,
        }

        # Left out when not given so the connector spec's own default applies, rather
        # than overwriting it with a null.
        optional_configuration = {
            'max_reviews_per_hotel': max_reviews_per_hotel,
            'review_scores': review_scores,
            'sort_reviews_by': sort_reviews_by,
            'lookback_days': lookback_days,
            'urls_per_run': urls_per_run,
            'parallel_runs': parallel_runs,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        streams_configuration = {
            'reviews': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Delighted(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Delighted', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, delighted_api_key: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2024-06-01T00:00:00Z'
        if 'T' not in start_date:
            start_date += 'T00:00:00Z'

        source_configuration = {
            'api_key': delighted_api_key,
            'since': start_date,
        }

        streams_configuration = {
            'survey_responses': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Discord(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Discord', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, channels: List[str], token: str,
            start_date: Optional[str] = None, lookback_days: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'channels': channels,
            'token': token,
            'start_date': start_date,
        }
        # source-discord 2.0.0: re-read window behind the cursor; omitted = the spec default (0, off).
        if lookback_days is not None:
            source_configuration['lookback_days'] = lookback_days

        streams_configuration = {
            'messages': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Freshdesk(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Freshdesk', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, domain: str, api_key: str,
            start_date: Optional[str] = None, requests_per_minute: int = 50, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'domain': domain,
            'start_date': start_date + 'T00:00:00Z',
            'api_key': api_key,
            'requests_per_minute': requests_per_minute
        }

        streams_configuration = {
            'agents': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite'
            },
            'companies': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite'
            },
            'groups': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite'
            },
            'roles': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite'
            },
            'satisfaction_ratings': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append'
            },
            'surveys': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite'
            },
            'tickets': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append'
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class G2Reviews(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'G2 Reviews', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, keywords: List[str], apify_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'keywords': keywords,
            'apify_token': apify_token,
            'start_date': start_date,
        }

        streams_configuration = {
            'reviews': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class GenesysAudio(AnecdoteConnection):
    # Optional source-genesys-audio settings passed through when given; the connector's own
    # defaults apply otherwise.
    OPTIONAL_SETTINGS = (
        'end_date', 'archive_bucket', 'archive_prefix', 'aws_region', 'aws_access_key_id',
        'aws_secret_access_key', 'prompt_profile', 'transcription_style', 'custom_vocabulary',
        'transcription_language', 'agent_arabic_names', 'agent_channel', 'min_duration_seconds',
        'include_conversations_without_audio', 'max_conversations_per_sync', 'concurrency',
        'requests_per_minute',
        # source-genesys-audio 2.1.x
        'transcription_model', 'settle_minutes', 'max_wait_hours', 'transcode_wait_seconds',
        'skip_unrecorded_conversations', 'bulk_lookups', 'prompt_profile_yaml',
    )

    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Genesys Audio', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int,
            genesys_region: str, client_id: str, client_secret: str, gemini_api_key: str,
            start_date: Optional[str] = None, **optional: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            # Every call is transcribed by Gemini, so a long first window is slow and costly.
            start_date = (datetime.today() - timedelta(days=7)).strftime('%Y-%m-%d')

        unknown = set(optional) - set(self.OPTIONAL_SETTINGS)
        if unknown:
            raise ValueError(f"unknown Genesys Audio settings: {', '.join(sorted(unknown))}")

        source_configuration = {
            'genesys_region': genesys_region,
            'client_id': client_id,
            'client_secret': client_secret,
            'gemini_api_key': gemini_api_key,
            'start_date': start_date[:10],
        }
        source_configuration.update({k: v for k, v in optional.items() if v is not None})

        streams_configuration = {
            'voiceconversations': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class GenesysConversations(AnecdoteConnection):
    """Genesys Cloud messages and emails (source-genesys-conversations).

    The name 'Genesys' is the S3 partition `source-name=genesys` that anecdote-pipeline's
    ('genesys', 'conversations') and ('genesys', 'emailconversations') preprocessors read.
    Calls come from GenesysAudio, so include_voice_calls defaults to False here: the connector
    can't read call audio, and every call it keeps costs requests and lands as an empty record.
    """
    OPTIONAL_SETTINGS = ('batch_size', 'concurrency')

    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Genesys', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int,
            genesys_region: str, client_id: str, client_secret: str,
            start_date: Optional[str] = None, include_voice_calls: bool = False, **optional: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=30)).strftime('%Y-%m-%d')

        unknown = set(optional) - set(self.OPTIONAL_SETTINGS)
        if unknown:
            raise ValueError(f"unknown Genesys settings: {', '.join(sorted(unknown))}")

        # The connector takes the region's two hosts rather than the region itself.
        region = genesys_region.strip().lower()
        source_configuration = {
            'region': region,
            'base_url': f'https://api.{region}',
            'auth_url': f'https://login.{region}/oauth/token',
            'client_id': client_id,
            'client_secret': client_secret,
            'start_date': start_date[:10],
            'include_voice_calls': bool(include_voice_calls),
        }
        source_configuration.update({k: v for k, v in optional.items() if v is not None})

        streams_configuration = {
            'conversations': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'emailconversations': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
        }

        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class GoogleMapsReviews(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Google Maps Reviews', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, urls: List[str], apify_token: str,
            start_date: Optional[str] = None, max_reviews: Optional[int] = None,
            include_reviewer_details: Optional[bool] = None,
            reviewer_max_per_sync: Optional[int] = None, reviewer_max_items: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'urls': urls,
            'apify_token': apify_token,
            'start_date': start_date,
        }

        # Left out when not given so the connector spec's own default applies, rather
        # than overwriting it with a null. `is not None` rather than truthiness: False
        # is meaningful here (reviewer enrichment explicitly off).
        optional_configuration = {
            'max_reviews': max_reviews,
            'include_reviewer_details': include_reviewer_details,
            'reviewer_max_per_sync': reviewer_max_per_sync,
            'reviewer_max_items': reviewer_max_items,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        streams_configuration = {
            'reviews': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class GooglePlayScraper(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Google Play Scraper', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, app_id: str,
            languages: Optional[Mapping[str, Any]] = None, start_date: Optional[str] = None, country: str = 'US',
            timeout_milliseconds: Optional[int] = None, max_reviews_per_request: Optional[int] = None,
            proxy_config: Optional[Mapping[str, Any]] = None, lookback_days: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if languages is None:
            languages = {'type': 'all'}
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'app_id': app_id,
            'languages': languages,
            'start_date': start_date,
            'country': country
        }
        if timeout_milliseconds is not None:
            source_configuration['timeout_milliseconds'] = timeout_milliseconds
        if max_reviews_per_request is not None:
            source_configuration['max_reviews_per_request'] = max_reviews_per_request
        # source-google-play-scraper 1.0.x: omitted when not given so the spec default (7) applies.
        if lookback_days is not None:
            source_configuration['lookback_days'] = lookback_days

        if not proxy_config:
            streams_configuration = {
                'reviews': {
                    'syncMode': 'incremental',
                    'destinationSyncMode': 'append',
                }
            }
        else:
            streams_configuration = {
                'reviews_proxy': {
                    'syncMode': 'incremental',
                    'destinationSyncMode': 'append',
                }
            }
            source_configuration['zyte_api_key'] = proxy_config['zyte_api_key']
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Gorgias(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Gorgias', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, api_key: str, subdomain: str,
            start_date: Optional[str] = None,
            timeout_milliseconds: Optional[int] = None,
            refresh_token: Optional[str] = None, client_id: Optional[str] = None,
            client_secret: Optional[str] = None, username: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        # source-gorgias 0.2.0 reads a `credentials` object. `api_key` keeps its name because VoC's Gorgias
        # sign-in stores the OAuth access token under it. With a username it is a private app's API token.
        if username:
            credentials = {'credentials': 'api_token', 'api_token': api_key, 'username': username}
        else:
            credentials = {'credentials': 'oauth2.0', 'access_token': api_key}
            # The connector refreshes the 24-hour access token on every run when it has all three.
            oauth = {'refresh_token': refresh_token, 'client_id': client_id, 'client_secret': client_secret}
            credentials.update({k: v for k, v in oauth.items() if v})

        source_configuration = {
            'credentials': credentials,
            'subdomain': subdomain,
            'start_date': start_date,
        }
        if timeout_milliseconds is not None:
            source_configuration['timeout_milliseconds'] = timeout_milliseconds

        streams_configuration = {
            'messages': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class HubSpot(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'HubSpot', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, access_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'
        source_configuration = {
            'start_date': start_date + 'T00:00:00Z',
            'credentials': {
                "credentials_title": "Private App Credentials",
                "access_token": access_token
            }
        }
        streams_configuration = {
            'tickets': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Intercom(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Intercom', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, access_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'access_token': access_token,
            'start_date': start_date + 'T00:00:00Z',
        }

        streams_configuration = {
            'conversation_parts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'conversations': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'tags': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite',
            },
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class IntercomThread(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Intercom Thread', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, access_token: str,
            start_date: Optional[str] = None, batch_size: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'access_token': access_token,
            'start_date': start_date + 'T00:00:00Z',
        }
        # source-intercom-thread 0.1.x; the spec has no default, so unset stays unset.
        if batch_size is not None:
            source_configuration['batch_size'] = batch_size

        streams_configuration = {
            'conversation_parts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'conversations': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)
    

class IntercomConversations(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Intercom Conversations', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )
        # Create metadata connection handler with modified parameters
        metadata_bucket_name = "anecdote-dwh-metadata-bucket"
        # No change in path format and schedule
        metadata_path_format = s3_path_format
        metadata_schedule = schedule
        
        self.metadata_connection = IntercomConversationsMetadata(
            airbyte_client, source_definition_id, destination_definition_id,
            metadata_bucket_name, s3_bucket_region, s3_format,
            metadata_schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, metadata_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, access_token: str,
            start_date: Optional[str] = None, excluded_names: Optional[List[str]] = None, 
            excluded_emails: Optional[List[str]] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')

        metadata_start_date = '2000-01-01'

        # First create the metadata connection
        metadata_response, metadata_error = self.metadata_connection.enable(
            workspace_id, customer_name, ind, access_token,
            metadata_start_date, excluded_names, excluded_emails
        )
        
        if metadata_error is not None:
            return metadata_response, metadata_error

        # Then create the main conversations connection
        source_configuration = {
            'access_token': access_token,
            'start_date': start_date,
        }
        if excluded_names is not None:
            source_configuration['excluded_names'] = excluded_names
        if excluded_emails is not None:
            source_configuration['excluded_emails'] = excluded_emails

        streams_configuration = {
            'conversations': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        # First disable the metadata connection
        metadata_response, metadata_error = self.metadata_connection.disable(workspace_id, customer_name, ind)
        if metadata_error is not None:
            return metadata_response, metadata_error
            
        # Then disable the main connection
        return self.disconnect(workspace_id, ind)
    
class IntercomConversationsMetadata(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Intercom Conversations Metadata', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )
        self.schedule = schedule

    @staticmethod
    def transform_name(name: str) -> str:
        return name.lower().replace(' ', '-').replace('\t', '-') \
            .replace('\n', '-').replace('\r', '-').replace('_', '-')

    def connect(
            self, workspace_id: str, customer_name: str, ind: int,
            source_configuration: Mapping[str, Any],
            streams_configuration: Mapping[str, Any]
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        name = 'intercom-conversations'
        customer_name = self.transform_name(customer_name)

        self.destination_configuration['s3_bucket_path'] = \
            'source-name={}/customer-name={}/source-index={}'.format(
                name, customer_name, ind
            )
        
        # If schedule is not set, set it to a default value
        if self.schedule is None:
            self.schedule = {
                "schedule_type": "cron",
                "schedule_data": {
                    "cron": {
                        "cronTimeZone": "UTC",
                        "cronExpression": "0 0 * * * ?"
                    }
                }
            }

        connection_name = self.name + ' | ' + str(ind)
        response, error_map = self.connection_create_safe_full(
            workspace_id, connection_name,
            'destination', '${SOURCE_NAMESPACE}', '',
            self.source_definition_id, source_configuration,
            self.destination_definition_id, self.destination_configuration,
            streams_configuration,
            'active',
            schedule_type=self.schedule.get("schedule_type"),
            schedule_data=self.schedule.get("schedule_data")
        )
        return response, error_map

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, access_token: str,
            start_date: Optional[str] = None, excluded_names: Optional[List[str]] = None, 
            excluded_emails: Optional[List[str]] = None
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2024-12-01'

        source_configuration = {
            'access_token': access_token,
            'start_date': start_date,
        }
        if excluded_names is not None:
            source_configuration['excluded_names'] = excluded_names
        if excluded_emails is not None:
            source_configuration['excluded_emails'] = excluded_emails

        streams_configuration = {
            'contacts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'tags': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'append',
            }
        }

        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)

class Kustomer(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Kustomer', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, api_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01T00:00:00Z'
        if 'T' not in start_date:
            start_date += 'T00:00:00Z'

        source_configuration = {
            'api_token': api_token,
            'start_date': start_date,
        }

        streams_configuration = {
            'messages': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class LinkedInPosts(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        # 'LinkedIn' lowercases to the 'linkedin' S3 partition that anecdote-pipeline
        # keys its preprocessor on (see misc.py), and names connections 'LinkedIn | <ind>'
        # the way the ones created by hand in the Airbyte UI already are.
        super().__init__(
            airbyte_client, 'LinkedIn', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, apify_token: str,
            keywords: Optional[List[str]] = None, start_date: Optional[str] = None,
            max_posts_per_keyword: Optional[int] = None, include_user_details: Optional[bool] = None,
            sort_by: Optional[str] = None, posted_limit: Optional[str] = None,
            target_urls: Optional[List[str]] = None, target_max_posts: Optional[int] = None,
            target_posted_limit: Optional[str] = None, include_reposts: Optional[bool] = None,
            include_quote_posts: Optional[bool] = None, collect_comments: Optional[bool] = None,
            comments_start_date: Optional[str] = None, comments_max_per_post: Optional[int] = None,
            comments_posted_limit: Optional[str] = None, comments_include_replies: Optional[bool] = None,
            **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        # A source is configured either by keywords (post search) or by target URLs
        # (posts of specific company/profile pages); both are sent every time because
        # the connector derives its streams from them, and an absent key and an empty
        # list mean the same thing to it.
        source_configuration = {
            'apify_token': apify_token,
            'start_date': start_date,
            'keywords': keywords or [],
            'target_urls': target_urls or [],
        }

        # Left out when not given so the connector spec's own default applies, rather
        # than overwriting it with a null.
        optional_configuration = {
            'max_posts_per_keyword': max_posts_per_keyword,
            'include_user_details': include_user_details,
            'sort_by': sort_by,
            'posted_limit': posted_limit,
            'target_max_posts': target_max_posts,
            'target_posted_limit': target_posted_limit,
            'include_reposts': include_reposts,
            'include_quote_posts': include_quote_posts,
            'collect_comments': collect_comments,
            'comments_start_date': comments_start_date,
            'comments_max_per_post': comments_max_per_post,
            'comments_posted_limit': comments_posted_limit,
            'comments_include_replies': comments_include_replies,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        # The connector exposes 'posts' only when keywords are set and 'target_posts'
        # only when target URLs are, so schema discovery returns one of the two and the
        # other is simply absent from the catalog — configuring both here is what lets
        # one class serve either way of setting the source up.
        streams_configuration = {
            'posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'target_posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class HackerNews(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Hacker News', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, queries: List[str], apify_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'queries': queries,
            'apify_token': apify_token,
            'start_date': start_date
        }

        streams_configuration = {
            'posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Substack(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Substack', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, urls: List[str], apify_token: str,
            start_date: Optional[str] = None, end_date: Optional[str] = None,
            max_posts_per_newsletter: Optional[int] = None, only_free: Optional[bool] = None,
            content_type: Optional[str] = None, include_comments: Optional[bool] = None,
            apify_memory_mbytes: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'urls': urls,
            'apify_token': apify_token,
            'start_date': start_date
        }

        optional_configuration = {
            'end_date': end_date,
            'max_posts_per_newsletter': max_posts_per_newsletter,
            'only_free': only_free,
            'content_type': content_type,
            'include_comments': include_comments,
            'apify_memory_mbytes': apify_memory_mbytes,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        streams_configuration = {
            'posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class YoutubeComments(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Youtube Comments', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, start_urls: List[str], apify_token: str,
            start_date: Optional[str] = None, max_videos_per_channel: Optional[int] = None,
            max_comments_per_video: Optional[int] = None, include_user_details: Optional[bool] = None,
            lookback_days: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'start_urls': start_urls,
            'apify_token': apify_token,
            'start_date': start_date
        }

        optional_configuration = {
            'max_videos_per_channel': max_videos_per_channel,
            'max_comments_per_video': max_comments_per_video,
            'include_user_details': include_user_details,
            'lookback_days': lookback_days,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        streams_configuration = {
            'comments': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Pendo(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Pendo', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, api_key: str, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        source_configuration = {
            'api_key': api_key
        }

        streams_configuration = {
            'report': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Reddit(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Reddit', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, urls: List[str], apify_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'urls': urls,
            'apify_token': apify_token,
            'start_date': start_date,
        }

        streams_configuration = {
            'comments': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)

class RedditApi(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Reddit Api', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, subreddits: List[str], client_id: str,
            client_secret: str, username: str, password: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'
        if 'T' not in start_date:
            start_date += 'T00:00:00Z'

        source_configuration = {
            'subreddits': subreddits,
            'client_id': client_id,
            'client_secret': client_secret,
            'username': username,
            'password': password,
            'start_date': start_date,
        }

        streams_configuration = {
            'comments': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class Discourse(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Discourse', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, base_url: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=180)).strftime('%Y-%m-%dT%H:%M:%SZ')
        else:
            # Ensure start_date is in the correct format
            if 'T' not in start_date:
                start_date = start_date + 'T00:00:00Z'
            elif not start_date.endswith('Z'):
                start_date = start_date + 'Z'

        source_configuration = {
            'base_url': base_url,
            'start_date': start_date,
        }

        streams_configuration = {
            'categories': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite',
            },
            'topics': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'posts': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'tags': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class SendBird(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'SendBird', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, application_id: str, token: str,
            start_date: Optional[str] = None,
            timeout_milliseconds: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            sendbird_start_date = datetime.now() - timedelta(days=30)
            start_date = sendbird_start_date.strftime('%Y-%m-%d')

        source_configuration = {
            'application_id': application_id,
            'token': token,
            'start_date': start_date,
        }
        if timeout_milliseconds is not None:
            source_configuration['timeout_milliseconds'] = timeout_milliseconds

        streams_configuration = {
            'messages': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class _SprinklrBase(AnecdoteConnection):
    """Shared by the two Sprinklr sources. Both use the source-sprinklr image; each syncs one stream.

    The connection name sets the S3 partition ('Sprinklr Cases' -> source-name=sprinklr-cases),
    which is what the pipeline's preprocessor registry keys on.
    """

    CONNECTION_NAME = ''
    STREAM = ''

    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, self.CONNECTION_NAME, source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    @staticmethod
    def _source_configuration(
            environment: str, credentials: Mapping[str, Any], client_id: Optional[str],
            start_date: Optional[str], default_days: int,
            update_database: Optional[bool], source_id: Optional[int],
            db_host: Optional[str], db_port: Optional[str], db_name: Optional[str],
            db_user: Optional[str], db_password: Optional[str],
            requests_per_hour: Optional[int]
    ) -> Mapping[str, Any]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=default_days)).strftime('%Y-%m-%d')

        source_configuration = {
            'environment': environment,
            'credentials': credentials,
            'start_date': start_date,
        }
        if client_id is not None and str(client_id) != '':
            source_configuration['client_id'] = str(client_id)
        if requests_per_hour is not None:
            source_configuration['requests_per_hour'] = int(requests_per_hour)

        # The refresh token works once, so the connector writes each new pair straight to
        # sources.params (same wiring as Zendesk Conversations).
        if update_database:
            source_configuration['update_database'] = update_database
            source_configuration['source_id'] = source_id
            source_configuration['db_host'] = db_host
            source_configuration['db_port'] = db_port
            source_configuration['db_name'] = db_name
            source_configuration['db_user'] = db_user
            source_configuration['db_password'] = db_password
        else:
            source_configuration['update_database'] = False
        return source_configuration

    # source-sprinklr 0.3.0 tuning settings, passed through when given (the connector's defaults apply
    # otherwise). Both streams read these; each subclass adds the ones only its stream reads.
    SHARED_SETTINGS = ('requests_per_second', 'api_host', 'token_request_style')
    OPTIONAL_SETTINGS: Tuple[str, ...] = ()

    def _add_optional_settings(self, source_configuration: dict, optional: Mapping[str, Any]) -> None:
        unknown = set(optional) - set(self.SHARED_SETTINGS) - set(self.OPTIONAL_SETTINGS)
        if unknown:
            raise ValueError(f"unknown {self.CONNECTION_NAME} settings: {', '.join(sorted(unknown))}")
        source_configuration.update({k: v for k, v in optional.items() if v is not None})

    def _streams_configuration(self) -> Mapping[str, Any]:
        return {
            self.STREAM: {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class SprinklrCases(_SprinklrBase):
    CONNECTION_NAME = 'Sprinklr Cases'
    STREAM = 'cases'
    OPTIONAL_SETTINGS = (
        'include_names', 'case_time_field', 'lookback_minutes', 'slice_hours', 'page_size',
        'message_batch_size', 'max_messages_per_case',
    )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, environment: str, credentials: Mapping[str, Any],
            client_id: Optional[str] = None, start_date: Optional[str] = None,
            include_messages: Optional[bool] = None, requests_per_hour: Optional[int] = None,
            update_database: Optional[bool] = None, source_id: Optional[int] = None,
            db_host: Optional[str] = None, db_port: Optional[str] = None,
            db_name: Optional[str] = None, db_user: Optional[str] = None,
            db_password: Optional[str] = None, **optional: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        source_configuration = dict(self._source_configuration(
            environment, credentials, client_id, start_date, 6,
            update_database, source_id, db_host, db_port, db_name, db_user, db_password,
            requests_per_hour
        ))
        if include_messages is not None:
            source_configuration['include_messages'] = bool(include_messages)
        self._add_optional_settings(source_configuration, optional)

        return self.connect(workspace_id, customer_name, ind, source_configuration, self._streams_configuration())


class SprinklrMentions(_SprinklrBase):
    CONNECTION_NAME = 'Sprinklr Mentions'
    STREAM = 'mentions'
    OPTIONAL_SETTINGS = ('mention_slice_hours', 'mention_lookback_hours', 'listening_rows')

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, environment: str, credentials: Mapping[str, Any],
            client_id: Optional[str] = None, start_date: Optional[str] = None,
            listening_request: Optional[str] = None, requests_per_hour: Optional[int] = None,
            update_database: Optional[bool] = None, source_id: Optional[int] = None,
            db_host: Optional[str] = None, db_port: Optional[str] = None,
            db_name: Optional[str] = None, db_user: Optional[str] = None,
            db_password: Optional[str] = None, **optional: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        source_configuration = dict(self._source_configuration(
            environment, credentials, client_id, start_date, 6,
            update_database, source_id, db_host, db_port, db_name, db_user, db_password,
            requests_per_hour
        ))
        if listening_request:
            source_configuration['listening_request'] = listening_request
        self._add_optional_settings(source_configuration, optional)

        return self.connect(workspace_id, customer_name, ind, source_configuration, self._streams_configuration())


class SteamReviews(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Steam Reviews', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, app_ids: List[str], apify_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'app_ids': app_ids,
            'apify_token': apify_token,
            'start_date': start_date + 'T00:00:00Z'
        }

        streams_configuration = {
            'reviews': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class SurveyMonkey(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'SurveyMonkey', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int,
            access_token: str, client_id: Optional[str] = None, client_secret: Optional[str] = None,
            survey_ids: Optional[List[str]] = None, origin: Optional[str] = None,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'
        if 'T' not in start_date:
            start_date += 'T00:00:00Z'

        source_configuration = {
            'credentials': {
                'auth_method': 'oauth2.0',
                'access_token': access_token
            },
            'start_date': start_date
        }

        if client_id:
            source_configuration['credentials']['client_id'] = client_id
        if client_secret:
            source_configuration['credentials']['client_secret'] = client_secret
        if survey_ids:
            source_configuration['survey_ids'] = survey_ids
        if origin:
            source_configuration['origin'] = origin

        streams_configuration = {
            'surveys': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'survey_responses': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'survey_pages': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite',
            },
            'survey_questions': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite',
            },
            'survey_collectors': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite',
            },
            'collectors': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'overwrite',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class SurveySparrow(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'SurveySparrow', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, access_token: str,
            survey_ids: Optional[List[str]] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        source_configuration = {
            'region': 'https://api.surveysparrow.com/v3',
            'access_token': access_token
        }
        if survey_ids is not None:
            source_configuration['survey_id'] = survey_ids
        streams_configuration = {
            'surveys': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)

class Tiktok(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Tiktok', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int,
            apify_token: str, profiles: List[str],
            start_date: Optional[str] = None, collect_comments: Optional[bool] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%d')

        source_configuration = {
            'apify_token': apify_token,
            'profiles': profiles,
            'start_date': start_date,
        }
        # `is not None`: an explicit False (comments off) must reach the connector; unset = spec default (true).
        if collect_comments is not None:
            source_configuration['collect_comments'] = collect_comments

        streams_configuration = {
            'comments': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class TiktokSearch(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Tiktok Search', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int,
            apify_token: str, search_queries: List[str],
            results_per_page: Optional[int] = None,
            max_profiles_per_query: Optional[int] = None,
            search_sorting: Optional[str] = None,
            search_date_posted: Optional[str] = None,
            scrape_comments: Optional[bool] = None,
            max_comments_per_post: Optional[int] = None,
            max_replies_per_comment: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        source_configuration = {
            'apify_token': apify_token,
            'search_queries': search_queries,
        }

        if results_per_page is not None:
            source_configuration['results_per_page'] = results_per_page
        if max_profiles_per_query is not None:
            source_configuration['max_profiles_per_query'] = max_profiles_per_query
        if search_sorting is not None:
            source_configuration['search_sorting'] = search_sorting
        if search_date_posted is not None:
            source_configuration['search_date_posted'] = search_date_posted
        if scrape_comments is not None:
            source_configuration['scrape_comments'] = scrape_comments
        if max_comments_per_post is not None:
            source_configuration['max_comments_per_post'] = max_comments_per_post
        if max_replies_per_comment is not None:
            source_configuration['max_replies_per_comment'] = max_replies_per_comment

        streams_configuration = {
            'search_results': {
                'syncMode': 'full_refresh',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class TripadvisorReviews(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        # 'Tripadvisor Reviews' lowercases to the 'tripadvisor-reviews' S3 partition that
        # anecdote-pipeline keys its preprocessor on — renaming this moves the data
        # somewhere the pipeline does not look.
        super().__init__(
            airbyte_client, 'Tripadvisor Reviews', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, start_urls: List[str], apify_token: str,
            start_date: Optional[str] = None, lookback_days: Optional[int] = None,
            urls_per_run: Optional[int] = None, parallel_runs: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'start_urls': start_urls,
            'apify_token': apify_token,
            'start_date': start_date,
        }

        # Left out when not given so the connector spec's own default applies, rather
        # than overwriting it with a null.
        optional_configuration = {
            'lookback_days': lookback_days,
            'urls_per_run': urls_per_run,
            'parallel_runs': parallel_runs,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        streams_configuration = {
            'reviews': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class TripComReviews(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        # Deliberately 'Trip Com Reviews' and not 'Trip.com Reviews': this name is
        # lowercased into the S3 partition 'source-name=...', and the transform replaces
        # spaces but not dots, so 'Trip.com Reviews' would land in 'trip.com-reviews'
        # while anecdote-pipeline keys its preprocessor on 'trip-com-reviews'. The
        # customer-facing name lives in source_definitions.public_name instead.
        super().__init__(
            airbyte_client, 'Trip Com Reviews', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, hotel_urls: List[str], apify_token: str,
            start_date: Optional[str] = None, max_reviews: Optional[int] = None,
            lookback_days: Optional[int] = None, parallel_runs: Optional[int] = None,
            sort_by: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        source_configuration = {
            'hotel_urls': hotel_urls,
            'apify_token': apify_token,
            'start_date': start_date,
        }

        # Left out when not given so the connector spec's own default applies, rather
        # than overwriting it with a null. sort_by defaults to an empty string in the
        # spec, so an empty value is a real choice and is passed through.
        optional_configuration = {
            'max_reviews': max_reviews,
            'lookback_days': lookback_days,
            'parallel_runs': parallel_runs,
            'sort_by': sort_by,
        }
        source_configuration.update({k: v for k, v in optional_configuration.items() if v is not None})

        streams_configuration = {
            'reviews': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class TrustpilotScraper(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Trustpilot Scraper', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, apify_token: str, app_name: str,
            start_date: Optional[str] = None,
            timeout_milliseconds: Optional[int] = None,
            reply_lookback_days: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'

        # Trustpilot blocks direct scraping; reviews are fetched via an Apify
        # actor, so apify_token is required (see source-trustpilot-scraper).
        source_configuration = {
            'apify_token': apify_token,
            'app_name': app_name,
            'start_date': start_date
        }
        if timeout_milliseconds is not None:
            source_configuration['timeout_milliseconds'] = timeout_milliseconds
        # source-trustpilot-scraper 0.3.0: 0 is meaningful (reply re-check off); unset = spec default (3).
        if reply_lookback_days is not None:
            source_configuration['reply_lookback_days'] = reply_lookback_days

        streams_configuration = {
            'reviews': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class TwitterMentions(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Twitter Mentions', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, bearer_token: str, search_query: str,
            start_date: Optional[str] = None,
            timeout_milliseconds: Optional[int] = None,
            streamer_api_key: Optional[str] = None,
            streamer_api_url: Optional[str] = None,
            search_endpoint: Optional[str] = None,
            max_tweets_per_request: Optional[int] = None,
            max_lookback_days: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%d')

        source_configuration = {
            'bearer_token': bearer_token,
            'search_query': search_query,
            'start_date': start_date,
        }
        if timeout_milliseconds is not None:
            source_configuration['timeout_milliseconds'] = timeout_milliseconds
        else:
            source_configuration['timeout_milliseconds'] = 3000
        # Connector 0.0.21+: with streamer_api_key set, each sync rotates across the streamer's token pool
        # (bearer_token becomes the fallback); search_endpoint "all" is full-archive search. Unset = old behaviour.
        optional = {'streamer_api_key': streamer_api_key, 'streamer_api_url': streamer_api_url,
                    'search_endpoint': search_endpoint,
                    # 0.0.22: page size, and the full-archive cost cap (spec default 90 days)
                    'max_tweets_per_request': max_tweets_per_request, 'max_lookback_days': max_lookback_days}
        source_configuration.update({k: v for k, v in optional.items() if v is not None})

        streams_configuration = {
            'tweets': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)



class TwitterTweets(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Twitter Tweets', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, apify_api_token: str, search_query: str,
            start_date: Optional[str] = None,
            timeout_milliseconds: Optional[int] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%d')

        source_configuration = {
            'apify_api_token': apify_api_token,
            'search_query': search_query,
            'start_date': start_date,
        }

        streams_configuration = {
            'tweets': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)





class Typeform(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Typeform', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, access_token: str,
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2022-01-01'
        source_configuration = {
            'start_date': start_date + 'T00:00:00Z',
            'credentials': {
                "auth_type": "access_token",
                "access_token": access_token
            }
        }
        streams_configuration = {
            'responses': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }
        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)


class ZendeskConversations(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Zendesk Conversations', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, subdomain: str, credentials: Mapping[str, Any],
            use_search_endpoint: Optional[bool] = None, query: Optional[str] = None,
            start_date: Optional[str] = None,
            update_database: Optional[bool] = None, source_id: Optional[int] = None,
            db_host: Optional[str] = None, db_port: Optional[str] = None,
            db_name: Optional[str] = None, db_user: Optional[str] = None,
            db_password: Optional[str] = None,
            ticket_sync_mode: Optional[str] = None, max_rate_limit_share: Optional[float] = None,
            fallback_rate_limit_per_minute: Optional[int] = None, comments_concurrency: Optional[int] = None,
            archived_backfill: Optional[bool] = None, head_refresh_minutes: Optional[int] = None,
            webhook: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.today() - timedelta(days=6)).strftime('%Y-%m-%dT%H:%M:%SZ')
        else:
            if 'T' not in start_date:
                start_date = start_date + 'T00:00:00Z'
            elif not start_date.endswith('Z'):
                start_date = start_date + 'Z'

        if use_search_endpoint is None:
            use_search_endpoint = False
        if (use_search_endpoint == True) and (query is None or query == ''):
            raise ValueError("query is required when use_search_endpoint is True")

        source_configuration = {
            'subdomain': subdomain,
            'credentials': credentials,
            'start_date': start_date,
            'use_search_endpoint': use_search_endpoint,
            'query': query,
        }

        if update_database:
            source_configuration['update_database'] = update_database
            source_configuration['source_id'] = source_id
            source_configuration['db_host'] = db_host
            source_configuration['db_port'] = db_port
            source_configuration['db_name'] = db_name
            source_configuration['db_user'] = db_user
            source_configuration['db_password'] = db_password

        # source-zendesk-conversations 3.0.0 settings; each left out when not given so the spec default
        # applies (False / 0 are meaningful: archived backfill off, head refresh off).
        optional = {
            'ticket_sync_mode': ticket_sync_mode,
            'max_rate_limit_share': max_rate_limit_share,
            'fallback_rate_limit_per_minute': fallback_rate_limit_per_minute,
            'comments_concurrency': comments_concurrency,
            'archived_backfill': archived_backfill,
            'head_refresh_minutes': head_refresh_minutes,
            'webhook': webhook,
        }
        source_configuration.update({k: v for k, v in optional.items() if v is not None})

        streams_configuration = {
            'conversations': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)
    

class ZendeskSupport(AnecdoteConnection):
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None
    ):
        super().__init__(
            airbyte_client, 'Zendesk Support', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )
        
        # Create metadata connection handlers
        metadata_bucket_name = "anecdote-dwh-metadata-bucket"
        metadata_path_format = """${NAMESPACE}/year=${YEAR}/month=${MONTH}/day=${DAY}/${EPOCH}_"""
        # No change in schedule
        metadata_schedule = schedule

        metadata_s3_format = {
            'format_type': 'Parquet',
            'page_size_kb': 1024,
            'block_size_mb': 255,
            'compression_codec': 'GZIP',
            'dictionary_encoding': True,
            'max_padding_size_mb': 8,
            'dictionary_page_size_kb': 1024
        }
        
        # Initialize metadata handlers for different streams
        self.metadata_handlers = {
            'users': ZendeskSupportUsersMetadata(
                airbyte_client, source_definition_id, destination_definition_id,
                metadata_bucket_name, s3_bucket_region, metadata_s3_format,
                metadata_schedule, s3_access_key_id, s3_secret_access_key,
                s3_endpoint, metadata_path_format, s3_file_name_pattern
            ),
            'brands': ZendeskSupportBrandsMetadata(
                airbyte_client, source_definition_id, destination_definition_id,
                metadata_bucket_name, s3_bucket_region, metadata_s3_format,
                metadata_schedule, s3_access_key_id, s3_secret_access_key,
                s3_endpoint, metadata_path_format, s3_file_name_pattern
            ),
            'groups': ZendeskSupportGroupsMetadata(
                airbyte_client, source_definition_id, destination_definition_id,
                metadata_bucket_name, s3_bucket_region, metadata_s3_format,
                metadata_schedule, s3_access_key_id, s3_secret_access_key,
                s3_endpoint, metadata_path_format, s3_file_name_pattern
            ),
            'organization_memberships': ZendeskSupportOrgMembershipsMetadata(
                airbyte_client, source_definition_id, destination_definition_id,
                metadata_bucket_name, s3_bucket_region, metadata_s3_format,
                metadata_schedule, s3_access_key_id, s3_secret_access_key,
                s3_endpoint, metadata_path_format, s3_file_name_pattern
            ),
            'ticket_fields': ZendeskSupportTicketFieldsMetadata(
                airbyte_client, source_definition_id, destination_definition_id,
                metadata_bucket_name, s3_bucket_region, metadata_s3_format,
                metadata_schedule, s3_access_key_id, s3_secret_access_key,
                s3_endpoint, metadata_path_format, s3_file_name_pattern
            )
        }

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, subdomain: str, credentials: Mapping[str, Any],
            start_date: Optional[str] = None, **passed_through: Any
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')

        metadata_start_date = '2000-01-01'

        # First enable all metadata connections        
        for handler in self.metadata_handlers.values():
            metadata_response, metadata_error = handler.enable(
                workspace_id, customer_name, ind, subdomain, credentials,
                metadata_start_date
            )
            if metadata_error is not None:
                return metadata_response, metadata_error

        # Then enable the main connection
        source_configuration = {
            'subdomain': subdomain,
            'start_date': start_date + 'T00:00:00Z',
            'credentials': credentials
        }

        streams_configuration = {
            'satisfaction_ratings': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append'
            },
            'tickets': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'ticket_comments': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            },
            'ticket_metrics': {
                'syncMode': 'incremental',
                'destinationSyncMode': 'append',
            }
        }

        self.pass_through(source_configuration, passed_through)
        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        # First disable all metadata connections
        for handler in self.metadata_handlers.values():
            metadata_response, metadata_error = handler.disable(workspace_id, customer_name, ind)
            if metadata_error is not None:
                return metadata_response, metadata_error
                
        # Then disable the main connection
        return self.disconnect(workspace_id, ind)


class ZendeskSupportMetadataBase(AnecdoteConnection):
    """Base class for all Zendesk Support metadata connections"""
    
    def __init__(
            self, airbyte_client: Client, source_definition_id: str, destination_definition_id: str,
            s3_bucket_name: str, s3_bucket_region: str, s3_format: Mapping[str, Any],
            schedule: Optional[Mapping[str, Any]] = None,
            s3_access_key_id: Optional[str] = None, s3_secret_access_key: Optional[str] = None,
            s3_endpoint: Optional[str] = None, s3_path_format: Optional[str] = None,
            s3_file_name_pattern: Optional[str] = None,
            stream_name: str = None
    ):
        super().__init__(
            airbyte_client, 'Zendesk Support Metadata', source_definition_id, destination_definition_id,
            s3_bucket_name, s3_bucket_region, s3_format,
            schedule,
            s3_access_key_id, s3_secret_access_key,
            s3_endpoint, s3_path_format,
            s3_file_name_pattern
        )
        self.stream_name = stream_name
        self.schedule = schedule

    def get_stream_config(self) -> Mapping[str, Any]:
        """Template method to be implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement get_stream_config")

    def get_connection_name_suffix(self) -> str:
        """Template method to be implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement get_connection_name_suffix")

    @staticmethod
    def transform_name(name: str) -> str:
        return name.lower().replace(' ', '-').replace('\t', '-') \
            .replace('\n', '-').replace('\r', '-').replace('_', '-')

    def connect(
            self, workspace_id: str, customer_name: str, ind: int,
            source_configuration: Mapping[str, Any],
            streams_configuration: Mapping[str, Any]
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        name = 'zendesk-support'
        customer_name = self.transform_name(customer_name)

        self.destination_configuration['s3_bucket_path'] = \
            '{}/source-name={}/customer-name={}/source-index={}'.format(
                self.stream_name, name, customer_name, ind
            )
        
        # If schedule is not set, set it to a default value
        if self.schedule is None:
            self.schedule = {
                "schedule_type": "cron",
                "schedule_data": {
                    "cron": {
                        "cronTimeZone": "UTC",
                        "cronExpression": "0 0 * * * ?"
                    }
                }
            }

        connection_name = self.name + ' ' + self.get_connection_name_suffix() + ' | ' + str(ind)
        response, error_map = self.connection_create_safe_full(
            workspace_id, connection_name,
            'destination', '${SOURCE_NAMESPACE}', '',
            self.source_definition_id, source_configuration,
            self.destination_definition_id, self.destination_configuration,
            streams_configuration,
            'active',
            schedule_type=self.schedule.get("schedule_type"),
            schedule_data=self.schedule.get("schedule_data")
        )
        return response, error_map

    def enable(
            self, workspace_id: str, customer_name: str, ind: int, subdomain: str, credentials: Mapping[str, Any],
            start_date: Optional[str] = None,
    ) -> Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        if start_date is None:
            start_date = '2000-01-01'

        source_configuration = {
            'subdomain': subdomain,
            'start_date': start_date + 'T00:00:00Z',
            'credentials': credentials
        }

        streams_configuration = {
            self.stream_name: self.get_stream_config()
        }

        return self.connect(workspace_id, customer_name, ind, source_configuration, streams_configuration)

    def disable(self, workspace_id: str, customer_name: str, ind: int) -> \
            Tuple[Optional[requests.Response], Optional[Mapping[str, Any]]]:
        return self.disconnect(workspace_id, ind)
        

class ZendeskSupportUsersMetadata(ZendeskSupportMetadataBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, stream_name='users', **kwargs)

    def get_stream_config(self) -> Mapping[str, Any]:
        return {
            'syncMode': 'incremental',
            'destinationSyncMode': 'append'
        }

    def get_connection_name_suffix(self) -> str:
        return 'Users'

class ZendeskSupportBrandsMetadata(ZendeskSupportMetadataBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, stream_name='brands', **kwargs)

    def get_stream_config(self) -> Mapping[str, Any]:
        return {
            'syncMode': 'full_refresh',
            'destinationSyncMode': 'append'
        }

    def get_connection_name_suffix(self) -> str:
        return 'Brands'

class ZendeskSupportGroupsMetadata(ZendeskSupportMetadataBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, stream_name='groups', **kwargs)

    def get_stream_config(self) -> Mapping[str, Any]:
        return {
            'syncMode': 'incremental',
            'destinationSyncMode': 'append'
        }

    def get_connection_name_suffix(self) -> str:
        return 'Groups'

class ZendeskSupportOrgMembershipsMetadata(ZendeskSupportMetadataBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, stream_name='organization_memberships', **kwargs)

    def get_stream_config(self) -> Mapping[str, Any]:
        return {
            'syncMode': 'incremental',
            'destinationSyncMode': 'append'
        }

    def get_connection_name_suffix(self) -> str:
        return 'Organization Memberships'

class ZendeskSupportTicketFieldsMetadata(ZendeskSupportMetadataBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, stream_name='ticket_fields', **kwargs)

    def get_stream_config(self) -> Mapping[str, Any]:
        return {
            'syncMode': 'incremental',
            'destinationSyncMode': 'append'
        }

    def get_connection_name_suffix(self) -> str:
        return 'Ticket Fields'





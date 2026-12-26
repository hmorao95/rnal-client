API reference
=============

Client
------

.. autoclass:: rnal.RnalClient
   :members: fields, count, counts, records, units, establishments, projects, to_file
   :show-inheritance:
   :exclude-members: distribution, project_url, default_base_url,
           default_timeout, rate_limit, default_rate, throttle_key, retry_policy,
           logger, error_class, key_env, key_params, key_header, key_required,
           missing_key_message, response_encoding, default_cache_ttl,
           force_user_agent, announce_each_attempt, default_connect_timeout,
           rate_limits, session_headers, adapter_retry_args, retry_methods,
           adapter_raise_on_status, retry_class, refused_statuses,
           throttle_redirects, caller_session, key_repr_name,
           chain_transport_cause, session_user_agent, live_retry_policy,
           give_up_on_last, announce_retry_kinds

.. autodata:: rnal.ROOT

.. autodata:: rnal.RATE_LIMIT
   :no-value:

.. autodata:: rnal.PAGE_SIZE

Registries
----------

.. automodule:: rnal.registries

.. autoclass:: rnal.registries.Registry
   :members:

.. autodata:: rnal.registries.REGISTRIES
   :no-value:

.. autofunction:: rnal.registries.registry_of

.. autofunction:: rnal.registries.where_clause

.. autofunction:: rnal.registries.sql_text

.. autofunction:: rnal.registries.days_of

Exceptions
----------

.. autoexception:: rnal.RnalError
   :show-inheritance:

.. autoexception:: rnal.RnalHTTPError
   :show-inheritance:

.. autoexception:: rnal.QueryError
   :show-inheritance:

.. autoexception:: rnal.BlockedError
   :show-inheritance:

Command line
------------

.. autofunction:: rnal.cli.main

.. autofunction:: rnal.cli.cli

Installation
============

Install Flask-FS2 with ``pip``:

.. code-block:: console

    $ pip install flask-fs2

Each backend has its own dependencies:

.. code-block:: console

    $ pip install 'flask-fs2[s3]'  # For Amazon S3 backend support
    $ pip install 'flask-fs2[swift]'  # For OpenStack swift backend support
    $ pip install 'flask-fs2[gridfs]'  # For GridFS backend support
    $ pip install 'flask-fs2[all]'  # To include all dependencies for all backends


The development version can be downloaded from
`GitHub <https://github.com/cgwire/flask-fs2>`_.

.. code-block:: console

    $ git clone https://github.com/cgwire/flask-fs2.git
    $ cd flask-fs2
    $ pip install -e '.[dev]'


Flask-FS2 requires Python 3.10 or later.
It also works with PyPy3.

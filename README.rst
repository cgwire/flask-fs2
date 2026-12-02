=========
Flask-FS2
=========

Simple and easy file storages for Flask.

|CI badge|


Compatibility
=============

Flask-FS2 requires Python >= 3.10 and Flask/Werkzeug >= 2.0.0.

Amazon S3 support requires Boto3.

GridFS support requires PyMongo 4.5+.

OpenStack Swift support requires python-swiftclient and python-keystoneclient.


Installation
============

You can install Flask-FS2 with pip:

.. code-block:: console

    $ pip install flask-fs2
    # or
    $ pip install 'flask-fs2[s3]'  # For Amazon S3 backend support
    $ pip install 'flask-fs2[swift]'  # For OpenStack swift backend support
    $ pip install 'flask-fs2[gridfs]'  # For GridFS backend support
    $ pip install 'flask-fs2[all]'  # To include all dependencies for all backends


Quick start
===========

.. code-block:: python

    from flask import Flask
    import flask_fs as fs

    app = Flask(__name__)
    fs.init_app(app)

    images = fs.Storage('images')


    if __name__ == '__main__':
        app.run(debug=True)


Documentation
=============

The full documentation lives in the `docs <https://github.com/cgwire/flask-fs2/blob/main/docs/README.rst>`__ folder:
`configuration <https://github.com/cgwire/flask-fs2/blob/main/docs/config.rst>`__, `backends <https://github.com/cgwire/flask-fs2/blob/main/docs/backends.rst>`__, and
`Mongoengine support <https://github.com/cgwire/flask-fs2/blob/main/docs/mongoengine.rst>`__.


Contributions
=============

All contributions are welcome as long as they respect the `C4
contract <https://rfc.zeromq.org/spec:42/C4>`__.

Code must follow the pep8 convention.

About authors
=============

Flask-FS2 is maintained by CGWire, a company based in France. We help animation
and VFX studios to collaborate better through efficient tooling.
We already work with more than 70 studios around the world.

It's a fork of `this project <https://github.com/noirbizarre/flask-fs>`__.

Visit `cg-wire.com <https://cg-wire.com>`__ for more information.

|CGWire Logo|

.. |CI badge| image:: https://github.com/cgwire/flask-fs2/actions/workflows/ci.yml/badge.svg
   :target: https://github.com/cgwire/flask-fs2/actions/workflows/ci.yml
.. |CGWire Logo| image:: https://zou.cg-wire.com/cgwire.png
   :target: https://cg-wire.com
